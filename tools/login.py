"""小米账号二维码登录 → 取出充电器的 token 与 ble_key，存到 config.json。

用法:  python tools/login.py
输出:
  qr.png           用米家 App 扫码用的二维码
  login_state.json 进度状态（waiting_scan / done / error）
  config.json      成功后的凭据 {mac, token, ble_key, did, name, model}
"""
import base64
import json
import logging
import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.xcloud import QrCodeXiaomiCloudClient, XiaomiCloudLoginError

QR_PATH = os.path.join(ROOT, "qr.png")
STATE_PATH = os.path.join(ROOT, "login_state.json")
CONFIG_PATH = os.path.join(ROOT, "config.json")

# 识别酷态科充电器
MODEL_HINTS = ("ad1204", "njcuk")
NAME_HINTS = ("酷态科", "cuktech", "充电", "ultra", "10号", "10 号", "电能充")


def save_state(**kw):
    kw["ts"] = int(time.time())
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(kw, f, ensure_ascii=False, indent=2)


def is_cuktech(dev) -> bool:
    model = (dev.model or "").lower()
    name = (dev.name or "").lower()
    return any(h in model for h in MODEL_HINTS) or any(h in name for h in NAME_HINTS)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="    %(message)s")
    save_state(stage="starting", msg="正在向小米服务器申请二维码…")

    client = QrCodeXiaomiCloudClient("cn")
    try:
        info = client.start_qr_login()
    except Exception as exc:
        save_state(stage="error", msg=f"获取二维码失败: {exc}")
        print(f"[!] 获取二维码失败: {exc}")
        return 1

    data_url = info.get("qr_image") or ""
    if "," in data_url:
        with open(QR_PATH, "wb") as f:
            f.write(base64.b64decode(data_url.split(",", 1)[1]))
        print(f"[+] 二维码已保存: {QR_PATH}")
    save_state(stage="waiting_scan", qr=QR_PATH, msg="请用米家 App 扫描二维码登录")

    # 等扫码（服务器给的二维码有效期）
    deadline = time.time() + max(60, int(getattr(client, "_timeout", 300)))
    while not client._poll_done and time.time() < deadline:
        time.sleep(1)

    if not client._poll_done:
        save_state(stage="error", msg="等待扫码超时，请重新运行")
        print("[!] 等待扫码超时")
        return 1
    if client._poll_error:
        save_state(stage="error", msg=str(client._poll_error))
        print(f"[!] 登录失败: {client._poll_error}")
        return 1

    print("[+] 扫码成功，正在换取登录凭据…")
    try:
        client.complete_qr_login()
    except Exception as exc:
        save_state(stage="error", msg=f"换取凭据失败: {exc}")
        print(f"[!] 换取凭据失败: {exc}")
        return 1

    print("[+] 登录成功，正在拉取设备列表…")
    try:
        devices = client.get_devices()
    except Exception as exc:
        save_state(stage="error", msg=f"拉取设备列表失败: {exc}")
        print(f"[!] 拉取设备列表失败: {exc}")
        return 1

    print(f"\n[*] 账号下共 {len(devices)} 台带凭据的设备：")
    for d in devices:
        tag = " <== 酷态科充电器" if is_cuktech(d) else ""
        print(f"    {d.name or '(无名)'} | model={d.model} | mac={d.mac} | did={d.did}{tag}")

    targets = [d for d in devices if is_cuktech(d)]
    if not targets:
        save_state(stage="error", msg="账号里没找到酷态科充电器，请确认它已绑定到米家")
        print("\n[!] 没找到酷态科充电器。请确认充电器已添加到米家 App 且在同一账号下。")
        return 1

    dev = targets[0]
    print(f"\n[*] 读取 {dev.name} 的蓝牙密钥…")
    try:
        ble_key = client.get_beaconkey(dev.did, timeout=15)
    except Exception as exc:
        ble_key = None
        print(f"    [!] 取密钥异常: {exc}")
    if not ble_key:
        save_state(stage="error", msg="取出 ble_key 失败")
        print("[!] 未能取到 ble_key")
        return 1

    cfg = {
        "mac": dev.mac,
        "token": dev.token,
        "ble_key": ble_key,
        "did": dev.did,
        "name": dev.name,
        "model": dev.model,
    }
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    save_state(stage="done", msg="凭据已保存", config=CONFIG_PATH)

    print(f"\n[+] 凭据已保存到 {CONFIG_PATH}")
    print(f"    mac     = {cfg['mac']}")
    print(f"    token   = {cfg['token']}  ({len(cfg['token'])} 字符)")
    print(f"    ble_key = {cfg['ble_key']}  ({len(cfg['ble_key'])} 字符)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
