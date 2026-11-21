"""认证 + 读取充电器全部状态。

用法:  python tools/status.py [--push 秒]
"""
import asyncio
import json
import logging
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.cuktech_ble.controller import CuktechBLEController
from src.cuktech_ble.protocol import PIID_NAMES, PIID_DISPLAY, SIID_CHARGER
from state import decode_port

CONFIG_PATH = os.path.join(ROOT, "config.json")
PORT_NAMES = {1: "C1", 2: "C2", 3: "C3", 4: "A "}

SETTINGS = [(SIID_CHARGER, p) for p in (5, 6, 7, 8, 9, 10, 11, 12, 13, 15, 16, 17, 18, 19, 20, 21)]


def load_cfg():
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)


def show(tag, piid, val, raw=None):
    name = PIID_NAMES.get(piid, f"PIID {piid}")
    disp = PIID_DISPLAY.get(piid, {})
    text = disp.get(val, val) if isinstance(val, int) else val
    extra = f"  ({text})" if text != val else ""
    rawtxt = f"  raw={raw.hex()}" if raw else ""
    print(f"  {tag} [{name:8s}] = {val}{extra}{rawtxt}")


async def main() -> int:
    push_secs = 8
    if "--push" in sys.argv:
        push_secs = int(sys.argv[sys.argv.index("--push") + 1])

    logging.basicConfig(level=logging.INFO, format="    [%(name)s] %(message)s")
    cfg = load_cfg()
    mac, token_hex = cfg["mac"], cfg["token"]
    print(f"[*] 设备 {cfg.get('name')} / {mac}")
    print(f"[*] token {token_hex} ({len(token_hex)//2} 字节)  ble_key {cfg['ble_key'][:8]}…\n")

    ctrl = CuktechBLEController(mac, bytes.fromhex(token_hex))
    try:
        print("[*] 连接…")
        await ctrl.connect()
        print(f"[+] 已连接 MTU={ctrl._mtu}")

        await ctrl.read_device_info()
        print(f"[+] 固件 {ctrl.firmware_version}  型号 {ctrl.device_model}\n")

        print("[*] 认证中…")
        ok = await ctrl.authenticate()
        if not ok:
            print("[!] 认证失败")
            return 2
        print("[+] 认证成功 ✔\n")

        print("[*] 读取设置项:")
        try:
            results = await ctrl.get_properties(SETTINGS)
            for (siid, piid), val in results.items():
                if val is not None:
                    show("", piid, val)
        except Exception as exc:
            print(f"    [!] 批量读取失败: {type(exc).__name__}: {exc}")

        print(f"\n[*] 监听端口数据推送 {push_secs} 秒（插上设备才会变化）…")
        loop = asyncio.get_running_loop()
        deadline = loop.time() + push_secs
        seen = {}
        while loop.time() < deadline:
            data = await ctrl.wait_notify("cmd_recv", timeout=1.5)
            if not data or len(data) < 4:
                continue
            if data[2] == 0x02:
                pt = ctrl.decrypt(data[4:])
                if not pt or len(pt) < 8:
                    continue
                b4, piid = pt[4], (pt[7] if len(pt) > 7 else -1)
                if b4 == 0x04 and piid in PORT_NAMES:
                    info = decode_port(piid, pt)
                    if info:
                        key = (info["voltage"], info["current"], info["power"])
                        if seen.get(piid) != key:
                            seen[piid] = key
                            print(f"  {PORT_NAMES[piid]}: V={info['voltage']:.1f} "
                                  f"I={info['current']:.1f} P={info['power']:.1f} "
                                  f"协议={info['protocol']}")
            elif data[2] == 0x00 and len(data) >= 6:
                fc = data[4] + 0x100 * data[5]
                for _ in range(fc):
                    await ctrl.wait_notify("cmd_recv", timeout=1.5)

        if not seen:
            print("  （这 8 秒内没有端口数据推送，属正常：未插设备或设备空闲）")
        print("\n[+] 测试结束")
        return 0
    except Exception as exc:
        print(f"\n[!] 异常: {type(exc).__name__}: {exc}")
        return 1
    finally:
        try:
            await ctrl.disconnect()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
