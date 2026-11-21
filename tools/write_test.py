"""写入能力验证：改一个能回读的设置，看设备是否真的执行。

用法:  python tools/write_test.py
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


async def set_(ctrl, piid, value):
    return await ctrl.send_miot_command(SIID_CHARGER, piid, value)


async def verify(ctrl, piid, target, label):
    """写入 → 回读 → 判定。返回 True 表示设备真的执行了。"""
    before = await get(ctrl, piid)
    r = await set_(ctrl, piid, target)
    await asyncio.sleep(0.8)
    after = await get(ctrl, piid)
    ok = after == target
    print(f"  {label}: {before} → 写 {target} → 回读 {after}   "
          f"{'✔ 已执行' if ok else '✘ 未执行'}   resp={r}")
    return ok, before


async def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="    [%(name)s] %(message)s")
    cfg = json.load(open(CONFIG_PATH, encoding="utf-8"))
    ctrl = CuktechBLEController(cfg["mac"], bytes.fromhex(cfg["token"]))
    results = {}
    try:
        await ctrl.connect()
        await ctrl.read_device_info()
        if not await ctrl.authenticate():
            print("[!] 认证失败")
            return 2

        print("\n[1] 息屏时间 (PIID 6): 1 → 2")
        ok, before = await verify(ctrl, 6, 2, "息屏时间")
        results["息屏"] = (ok, before)          # 备份原值

        print("\n[2] 场景模式 (PIID 5): 当前 → 另一个值 → 恢复")
        cur5 = await get(ctrl, 5)
        alt5 = 2 if cur5 != 2 else 3
        ok5, _ = await verify(ctrl, 5, alt5, "场景模式")
        await asyncio.sleep(0.5)
        await set_(ctrl, 5, cur5)
        print(f"    已恢复场景模式 = {cur5}（回读 {await get(ctrl, 5)}）")

        print("\n[3] 语言 (PIID 13): → 0 英文（请盯屏幕）")
        ok13, cur13 = await verify(ctrl, 13, 0, "语言")
        await asyncio.sleep(3.0)
        print(f"    恢复语言 = {cur13}")
        await set_(ctrl, 13, cur13)

        print("\n[4] 恢复息屏时间 =", before)
        await set_(ctrl, 6, before)

        print("\n=== 结论 ===")
        print(f"  息屏时间写入: {'有效' if results['息屏'][0] else '无效'}")
        print(f"  场景模式写入: {'有效' if ok5 else '无效'}")
        print(f"  语言写入:     {'有效' if ok13 else '无效'}")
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
