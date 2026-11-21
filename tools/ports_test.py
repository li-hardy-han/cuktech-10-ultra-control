"""对照测试：端口数据 GET 解码 vs 推送解码 是否一致。

先 GET PIID1-4 的原始响应帧，用 state.decode_port 解码；
再监听推送 10 秒，用同样的 decode_port 解码，对比两边数值。
顺带用 decode_pdo_caps 解 PIID17/18 的端口协议能力。
"""
import asyncio
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.cuktech_ble import CuktechBLEController, protocol  # noqa: E402
import state as app_state  # noqa: E402

PORT_PIIDS = {1: "C1", 2: "C2", 3: "C3", 4: "A"}


def load_config() -> dict:
    return json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


async def listen_push(ctrl, seconds: float):
    """监听 cmd_recv 推送，解码端口帧。"""
    import time
    deadline = time.monotonic() + seconds
    got = []
    while time.monotonic() < deadline:
        data = await ctrl.wait_notify("cmd_recv", timeout=min(deadline - time.monotonic(), 1.0))
        if not data:
            continue
        try:
            if data[2] == 0x02 and len(data) >= 4:
                pt = ctrl.decrypt(data[4:])
                if pt and len(pt) >= 8:
                    piid = pt[7]
                    if piid in PORT_PIIDS:
                        dec = app_state.decode_port(piid, pt)
                        got.append((PORT_PIIDS[piid], dec))
                        print(f"  [推送] {PORT_PIIDS[piid]}: {dec}")
                    else:
                        print(f"  [推送] 其他属性 piid={piid} b4={pt[4]:02x}")
        except Exception as exc:  # noqa: BLE001
            print(f"  [推送] 解码失败: {type(exc).__name__}: {exc}")
    return got


async def main() -> int:
    cfg = load_config()
    token = bytes.fromhex(cfg["token"])
    ctrl = CuktechBLEController(cfg["mac"], token)
    print(f"连接 {cfg['mac']} …")
    await ctrl.connect()
    print("认证…")
    ok = await ctrl.authenticate()
    if not ok:
        print("[!] 认证失败")
        await ctrl.disconnect()
        return 2
    print("认证成功，先 GET 四个端口原始帧：")
    results = {}
    for piid, name in PORT_PIIDS.items():
        resp = await ctrl.send_miot_command(protocol.SIID_CHARGER, piid, value=None)
        raw = resp.get("raw") if resp else None
        print(f"  GET PIID{piid} ({name}): value={resp.get('value') if resp else None} "
              f"raw={raw.hex(' ') if raw else None}")
        if raw:
            dec = app_state.decode_port(piid, raw)
            print(f"    decode_port → {dec}")
            results[name] = dec
        # PIID17/18 协议能力
    for piid, hi, lo in ((17, "c1", "c2"), (18, "c3", "a")):
        resp = await ctrl.send_miot_command(protocol.SIID_CHARGER, piid, value=None)
        if resp and resp.get("value") is not None:
            caps = app_state.decode_pdo_caps(resp["value"], hi, lo)
            print(f"  PIID{piid} 能力: value={resp['value']} → {caps}")

    print(f"\n监听推送 10 秒（期间可插拔设备观察）…")
    await listen_push(ctrl, 10.0)

    await ctrl.disconnect()
    print("完成")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
