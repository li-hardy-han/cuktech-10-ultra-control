"""判断 PIID 14（显示界面）在本固件里是否真的实现。

思路：写入非法值。
  - 若设备对 PIID 14 的非法值照样回 ACK → 它不校验该 PIID，很可能根本没实现。
  - 对照：对已知有效的 PIID 6（息屏时间）写非法值，看设备是否区别对待。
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


async def get(ctrl, piid):
    r = await ctrl.send_miot_command(SIID_CHARGER, piid)
    return None if not r else r.get("value")


async def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="    [%(name)s] %(message)s")
    cfg = json.load(open(CONFIG_PATH, encoding="utf-8"))
    ctrl = CuktechBLEController(cfg["mac"], bytes.fromhex(cfg["token"]))
    try:
        await ctrl.connect()
        await ctrl.read_device_info()
        if not await ctrl.authenticate():
            print("[!] 认证失败")
            return 2

        cur6 = await get(ctrl, 6)
        print(f"当前息屏时间 PIID6 = {cur6}\n")

        for v in (9, 0):
            r = await ctrl.send_miot_command(SIID_CHARGER, 14, v)
            print(f"PIID 14 ← 非法值 {v}: {r}")

        r = await ctrl.send_miot_command(SIID_CHARGER, 6, 9)
        await asyncio.sleep(0.8)
        print(f"PIID 6  ← 非法值 9: {r}")
        print(f"        回读 PIID6 = {await get(ctrl, 6)}（原值 {cur6}）")

        # 恢复
        await ctrl.send_miot_command(SIID_CHARGER, 6, cur6)
        await ctrl.send_miot_command(SIID_CHARGER, 14, 1)
        print(f"\n已恢复 PIID6 = {await get(ctrl, 6)}")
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
