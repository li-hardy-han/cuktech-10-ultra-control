"""扫描附近 BLE 设备，找出酷态科充电器。

用法:  python tools/scan.py [秒数]
"""
import asyncio
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from bleak import BleakScanner

# 已知特征：10 Ultra 广播名含 NJCUK / CUKTECH / AD1204U 等；服务 0xFE95
MI_SERVICE = "0000fe95-0000-1000-8000-00805f9b34fb"
NAME_HINTS = ("njcuk", "cuktech", "ad1204", "charger", "ultra")


async def main(seconds: int = 10) -> None:
    print(f"[*] 扫描 {seconds} 秒...")
    found = await BleakScanner.discover(timeout=seconds, return_adv=True)
    rows = []
    for dev, adv in found.values():
        name = adv.local_name or dev.name or ""
        uuids = [u.lower() for u in (adv.service_uuids or [])]
        is_mi = MI_SERVICE in uuids
        is_target = any(h in name.lower() for h in NAME_HINTS) or is_mi
        rows.append((is_target, adv.rssi or -999, dev.address, name, is_mi, len(uuids)))

    rows.sort(key=lambda r: (not r[0], -r[1]))
    print(f"\n共 {len(rows)} 个设备，标记 <<< 的是疑似目标：\n")
    for is_target, rssi, addr, name, is_mi, nuuid in rows:
        mark = " <<<" if is_target else ""
        mi = " [0xFE95]" if is_mi else ""
        print(f"  {addr}  RSSI={rssi:4d}  {name or '(无名)'}{mi}{mark}")


if __name__ == "__main__":
    secs = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    asyncio.run(main(secs))
