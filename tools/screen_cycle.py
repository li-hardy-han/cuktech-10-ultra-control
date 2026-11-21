"""让充电器屏幕依次切换 1-5 号界面，方便人眼确认。

用法:  python tools/screen_cycle.py [每屏停留秒数]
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
from src.cuktech_ble.protocol import SIID_CHARGER

CONFIG_PATH = os.path.join(ROOT, "config.json")


async def main() -> int:
    dwell = float(sys.argv[1]) if len(sys.argv) > 1 else 4.0
    logging.basicConfig(level=logging.WARNING, format="    [%(name)s] %(message)s")
    cfg = json.load(open(CONFIG_PATH, encoding="utf-8"))
    ctrl = CuktechBLEController(cfg["mac"], bytes.fromhex(cfg["token"]))
    try:
        await ctrl.connect()
        await ctrl.read_device_info()
        if not await ctrl.authenticate():
            print("[!] 认证失败")
            return 2
        print(f"[*] 开始循环切换界面，每屏 {dwell} 秒，共 2 轮\n")
        for rnd in (1, 2):
            for n in (1, 2, 3, 4, 5):
                r = await ctrl.send_miot_command(SIID_CHARGER, 14, n)
                mark = "OK " if r else "失败"
                print(f"  第{rnd}轮  界面 {n} → {mark}")
                await asyncio.sleep(dwell)
        print("\n[+] 循环结束，切回界面 1")
        await ctrl.send_miot_command(SIID_CHARGER, 14, 1)
        return 0
    except Exception as exc:
        print(f"[!] 异常: {type(exc).__name__}: {exc}")
        return 1
    finally:
        try:
            await ctrl.disconnect()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
