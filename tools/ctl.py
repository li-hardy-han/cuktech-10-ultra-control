"""通用读写工具：直接对任意 PIID 收发命令。

用法:
    python tools/ctl.py get 5
    python tools/ctl.py set 5 2
    python tools/ctl.py screen 3      # PIID 14 进入界面 1-5
    python tools/ctl.py ports 15      # PIID 16 端口位掩码
    python tools/ctl.py list          # 读全部已知 PIID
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

CONFIG_PATH = os.path.join(ROOT, "config.json")
READABLE = (5, 6, 7, 8, 9, 10, 11, 12, 13, 15, 16, 17, 18, 19, 20, 21)


def describe(piid, val):
    name = PIID_NAMES.get(piid, f"PIID {piid}")
    disp = PIID_DISPLAY.get(piid, {})
    text = disp.get(val, "") if isinstance(val, int) else ""
    return f"{name} = {val}" + (f"  ({text})" if text else "")


async def main(argv) -> int:
    logging.basicConfig(level=logging.WARNING, format="    [%(name)s] %(message)s")
    if len(argv) < 2:
        print(__doc__)
        return 64

    cfg = json.load(open(CONFIG_PATH, encoding="utf-8"))
    ctrl = CuktechBLEController(cfg["mac"], bytes.fromhex(cfg["token"]))
    cmd = argv[1].lower()

    try:
        await ctrl.connect()
        await ctrl.read_device_info()
        if not await ctrl.authenticate():
            print("[!] 认证失败")
            return 2

        if cmd == "list":
            res = await ctrl.get_properties([(SIID_CHARGER, p) for p in READABLE])
            for (siid, piid), val in res.items():
                print("  " + (describe(piid, val) if val is not None else f"PIID {piid} = (无响应)"))
            return 0

        if cmd == "get":
            piid = int(argv[2])
            r = await ctrl.send_miot_command(SIID_CHARGER, piid)
            print(f"  原始响应: {r}")
            if r and r.get("value") is not None:
                print("  " + describe(piid, r["value"]))
            return 0 if r else 1

        if cmd in ("set", "screen", "ports"):
            if cmd == "set":
                piid, value = int(argv[2]), int(argv[3])
            elif cmd == "screen":
                piid, value = 14, int(argv[2])
            else:
                piid, value = 16, int(argv[2])
            r = await ctrl.send_miot_command(SIID_CHARGER, piid, value)
            print(f"  写入 PIID {piid} = {value}  →  {r}")
            if r:
                # 回读验证
                await asyncio.sleep(0.6)
                check = await ctrl.send_miot_command(SIID_CHARGER, piid) if piid != 14 else None
                print(f"  回读: {check if check else '（该 PIID 只写，无法回读，以设备屏幕为准）'}")
                return 0
            return 1

        print(f"[!] 未知命令: {cmd}")
        return 64
    except Exception as exc:
        print(f"[!] 异常: {type(exc).__name__}: {exc}")
        return 1
    finally:
        try:
            await ctrl.disconnect()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv)))
