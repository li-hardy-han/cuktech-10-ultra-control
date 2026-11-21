"""小米账号登录：米家 App 扫码 / 用浏览器登录，成功后写出 config.json。

流程（小米云官方那套设备码登录）：
1. `/longPolling/loginUrl` 拿二维码图片 + 登录页 URL + 长轮询端点（顺便就起线程去轮询）
2. 两种完成方式，走的是**同一个长轮询**：
   - 扫码：把二维码显示在面板里，用米家 App 扫
   - 浏览器：把登录页丢给系统默认浏览器，用户在里面登录（Edge 已登录的话往往点一下就完事）
3. 长轮询返回后拿到 ssecurity + 一次性 location，跟一次拿 serviceToken
4. 用 serviceToken 问云要设备列表（带 token 的），再问 ble_key（beaconkey）
5. 写 config.json，返回给界面去连接

安全提醒：本模块的产物 config.json 里有设备 token 与蓝牙密钥，等价于充电器的钥匙，
不要提交到仓库、不要发给别人。日志里只打印长度与后四位。
"""
from __future__ import annotations

import json
import logging
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Callable, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:                 # 允许 python app/xlogin.py 直接跑
    sys.path.insert(0, str(ROOT))

from src.xcloud import QrCodeXiaomiCloudClient, XiaomiCloudLoginError  # noqa: E402

_LOGGER = logging.getLogger("cuktech.login")

# 型号/名字里带这些字样的，优先当成 10 号 Ultra（AD1204）
DEVICE_HINTS = ("njcuk", "ad1204", "cuktech", "charger", "10u")

POLL_TICK = 0.5           # 轮询 client 状态的间隔（秒）
BEACONKEY_TIMEOUT = 20.0  # 取蓝牙密钥的 HTTP 超时


def _mask(secret: str, keep: int = 4) -> str:
    """日志里只留长度和末几位。"""
    if not secret:
        return "<空>"
    return f"len={len(secret)} …{secret[-keep:]}"


class LoginManager:
    """一次登录会话的完整状态机。

    state:
      idle      还没开始
      waiting   二维码已生成，等用户扫码 / 浏览器登录
      fetching  已登录，正在向云端要设备与蓝牙密钥
      need_pick 账号下有多台可用设备，等用户选
      ready     完成，config.json 已写好（config 字段里有内容）
      error     失败（message 里有原因）
      cancelled 用户取消
    """

    def __init__(self, config_path: Path, on_event: Optional[Callable[[str, str], None]] = None):
        self._config_path = Path(config_path)
        self._on_event = on_event
        self._lock = threading.Lock()
        self._client: Optional[QrCodeXiaomiCloudClient] = None
        self._thread: Optional[threading.Thread] = None
        self._cancel = threading.Event()
        self._state = "idle"
        self._message = ""
        self._qr: Optional[str] = None
        self._login_url: Optional[str] = None
        self._devices: list[dict] = []
        self._config: Optional[dict] = None
        self._started_at = 0.0
        self._expires_in = 300
        self._mode = "qr"

    # ---------- 对外接口 ----------

    def start(self, mode: str = "qr") -> dict:
        """开始一次登录。mode = qr（面板里显示二维码）| browser（交给系统浏览器）。"""
        self.cancel()                      # 先收掉上一轮
        self._cancel.clear()
        self._mode = mode
        self._config = None
        self._devices = []
        self._set("waiting", "正在获取二维码…")

        try:
            client = QrCodeXiaomiCloudClient()
            info = client.start_qr_login()
        except Exception as e:             # noqa: BLE001 - 网络错误原样回给界面
            _LOGGER.exception("获取二维码失败")
            self._set("error", f"获取二维码失败：{e}")
            return self.status()

        self._client = client
        self._qr = info.get("qr_image")
        self._login_url = info.get("login_url")
        self._started_at = time.time()
        self._expires_in = int(getattr(client, "_timeout", 300) or 300)

        if mode == "browser" and self._login_url:
            # Edge 里已经登录过小米账号的话，这一步往往几秒就完成
            try:
                webbrowser.open(self._login_url)
                self._set("waiting", "已在你常用的浏览器里打开登录页，登录完成后这里会自动继续")
            except Exception as e:         # noqa: BLE001
                _LOGGER.warning("打开浏览器失败：%s", e)
                self._set("waiting", "无法自动打开浏览器，请把下面的链接复制到浏览器打开")
        else:
            self._set("waiting", "用米家 App 扫下面的二维码")

        self._thread = threading.Thread(target=self._wait_and_finish, args=(client,), daemon=True)
        self._thread.start()
        return self.status()

    def status(self) -> dict:
        with self._lock:
            remain = max(0, int(self._expires_in - (time.time() - self._started_at))) \
                if self._state == "waiting" else 0
            return {
                "state": self._state,
                "message": self._message,
                "qr": self._qr,
                "login_url": self._login_url,
                "mode": self._mode,
                "remain": remain,
                "devices": list(self._devices),
                "config": dict(self._config) if self._config else None,
                "config_path": str(self._config_path),
            }

    def pick(self, did: str) -> dict:
        """多台设备时选一台，继续收尾。"""
        if self._state != "need_pick":
            return self.status()
        dev = next((d for d in self._devices if d.get("did") == did), None)
        if dev is None:
            return self.status()
        client = self._client
        self._set("fetching", f"正在获取「{dev.get('name') or '设备'}」的蓝牙密钥…")
        self._thread = threading.Thread(target=self._finish_with, args=(client, dev), daemon=True)
        self._thread.start()
        return self.status()

    def cancel(self) -> dict:
        self._cancel.set()
        client = self._client
        if client is not None:
            try:
                client.stop_poll()      # 让后台长轮询线程别继续轮 5 分钟
            except Exception:           # noqa: BLE001 - 老版本没有这个方法也无所谓
                pass
        th = self._thread
        if th and th.is_alive() and th is not threading.current_thread():
            th.join(timeout=1.0)
        self._thread = None
        if self._state not in ("ready", "idle"):
            self._set("cancelled", "已取消")
        return self.status()

    # ---------- 内部 ----------

    def _wait_and_finish(self, client: QrCodeXiaomiCloudClient) -> None:
        deadline = time.time() + self._expires_in + 30
        while time.time() < deadline:
            if self._cancel.is_set():
                return
            if client._poll_done:          # noqa: SLF001 - 上游就是这么暴露的
                break
            # 二维码快过期时把倒计时刷给界面
            self._heartbeat()
            time.sleep(POLL_TICK)
        else:
            self._set("error", "二维码已过期，请刷新后重试")
            return

        if client._poll_error:             # noqa: SLF001
            self._set("error", str(client._poll_error))
            return

        self._set("fetching", "登录成功，正在向小米云要设备列表…")
        try:
            client.complete_qr_login()
            _LOGGER.info("serviceToken: %s", _mask(client._service_token or ""))
            devices = client.get_devices()
        except XiaomiCloudLoginError as e:
            self._set("error", str(e))
            return
        except Exception as e:             # noqa: BLE001
            _LOGGER.exception("拉取设备失败")
            self._set("error", f"拉取设备失败：{e}")
            return

        if not devices:
            self._set("error", "这个小米账号下没有可用的设备（需要在米家里添加过 10 号 Ultra）")
            return

        picked = self._rank(devices)
        if len(picked) > 1:
            self._devices = [{"did": d.did, "name": d.name, "model": d.model, "mac": d.mac}
                             for d in picked]
            self._set("need_pick", f"账号下有 {len(picked)} 台设备，请选择要连接的那一台")
            return

        self._finish_with(client, {"did": picked[0].did, "name": picked[0].name,
                                   "model": picked[0].model, "mac": picked[0].mac,
                                   "_token": picked[0].token})

    def _finish_with(self, client: QrCodeXiaomiCloudClient, dev: dict) -> None:
        token = dev.get("_token")
        if token is None:                   # 从 need_pick 进来时要重新查一次
            try:
                all_devs = client.get_devices()
            except Exception as e:          # noqa: BLE001
                self._set("error", f"重新获取设备失败：{e}")
                return
            match = next((d for d in all_devs if d.did == dev.get("did")), None)
            if match is None:
                self._set("error", "设备已不在账号下，请重新登录")
                return
            token = match.token
            dev = {"did": match.did, "name": match.name, "model": match.model, "mac": match.mac}

        if self._cancel.is_set():
            return
        try:
            key = client.get_beaconkey(dev["did"], timeout=BEACONKEY_TIMEOUT)
        except Exception as e:              # noqa: BLE001
            _LOGGER.exception("获取 beaconkey 失败")
            self._set("error", f"获取蓝牙密钥失败：{e}")
            return
        if not key:
            self._set("error", "取不到蓝牙密钥（beaconkey）。请确认这台设备在米家里已升级过固件、且支持蓝牙直连")
            return

        cfg = {
            "name": dev.get("name") or "酷态科 10U",
            "model": dev.get("model") or "",
            "mac": (dev.get("mac") or "").upper(),
            "token": token,
            "ble_key": key,
            "did": dev.get("did") or "",
        }
        try:
            self._config_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
        except Exception as e:              # noqa: BLE001
            self._set("error", f"写入 {self._config_path.name} 失败：{e}")
            return

        _LOGGER.info("登录完成：%s (%s) mac=%s token=%s ble_key=%s -> %s",
                     cfg["name"], cfg["model"], cfg["mac"], _mask(cfg["token"]),
                     _mask(cfg["ble_key"]), self._config_path)
        with self._lock:
            self._config = cfg
        self._set("ready", f"已登录：{cfg['name']}")

    def _heartbeat(self) -> None:
        """等待期间更新剩余秒数（不改变 state）。"""
        with self._lock:
            if self._state == "waiting":
                remain = max(0, int(self._expires_in - (time.time() - self._started_at)))
                self._message = f"{self._base_message()}（剩 {remain} 秒）"

    def _base_message(self) -> str:
        return ("用米家 App 扫下面的二维码" if self._mode == "qr"
                else "已在浏览器打开登录页，登录完成后会自动继续")

    def _set(self, state: str, message: str) -> None:
        with self._lock:
            self._state = state
            self._message = message
        _LOGGER.info("登录状态：%s - %s", state, message)
        if self._on_event:
            try:
                self._on_event(state, message)
            except Exception:               # noqa: BLE001
                pass

    @staticmethod
    def _rank(devices: list) -> list:
        """把像 10 号 Ultra 的排前面。"""
        def score(d) -> int:
            blob = f"{getattr(d, 'model', '')} {getattr(d, 'name', '')}".lower()
            return -sum(1 for h in DEVICE_HINTS if h in blob)
        return sorted(devices, key=score)


def load_config(path: Path) -> Optional[dict]:
    """读 config.json；缺字段当作没配好。"""
    try:
        cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:                       # noqa: BLE001
        return None
    if not cfg.get("mac") or not cfg.get("token"):
        return None
    return cfg


def main() -> None:
    """命令行登录：python tools/login.py [--browser]"""
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    config_path = ROOT / "config.json"
    mgr = LoginManager(config_path)
    mode = "browser" if "--browser" in sys.argv else "qr"
    st = mgr.start(mode)
    if st["state"] == "error":
        print("✗", st["message"])
        return
    if mode == "qr" and st.get("qr"):
        import base64
        data = st["qr"].split(",", 1)[-1]
        out = ROOT / "qr.png"
        out.write_bytes(base64.b64decode(data))
        print(f"二维码已保存：{out}\n用米家 App 扫码，或打开：{st['login_url']}")
    print("等待登录…（Ctrl+C 取消）")
    try:
        while True:
            st = mgr.status()
            if st["state"] in ("ready", "error", "cancelled"):
                break
            if st["state"] == "need_pick":
                print("可选设备：")
                for i, d in enumerate(st["devices"], 1):
                    print(f"  {i}. {d['name']} ({d['model']}) {d['mac']}")
                pick = input("输入序号：").strip()
                try:
                    did = st["devices"][int(pick) - 1]["did"]
                except Exception:           # noqa: BLE001
                    print("序号无效")
                    continue
                mgr.pick(did)
            time.sleep(1.0)
    except KeyboardInterrupt:
        mgr.cancel()
    st = mgr.status()
    if st["state"] == "ready":
        cfg = st["config"]
        print(f"✔ 已写入 {st['config_path']}")
        print(f"  名称：{cfg['name']}\n  型号：{cfg['model']}\n  MAC：{cfg['mac']}")
    else:
        print("✗", st["message"])


if __name__ == "__main__":
    main()
