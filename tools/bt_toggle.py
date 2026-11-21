"""重置蓝牙无线电：关 → 等 → 开 → 再扫描。

适配器显示 OK 但扫不到任何设备时，通常是 BLE 栈状态机卡住，
把无线电关掉再打开可以让驱动重新初始化。
"""
import asyncio
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from winrt.windows.devices.radios import Radio, RadioState, RadioAccessStatus


async def main() -> int:
    access = await Radio.request_access_async()
    print("无线电访问权限:", access, "(1=允许)")
    if access != RadioAccessStatus.ALLOWED:
        print("[!] 没有无线电访问权限")
        return 2

    radios = await Radio.get_radios_async()
    # RadioKind: Other=0, WiFi=1, MobileBroadband=2, Bluetooth=3, FM=4
    bt = [r for r in radios if r.kind == 3]
    if not bt:
        print("[!] 没找到蓝牙无线电")
        return 2

    radio = bt[0]
    print(f"名称: {radio.name}  初始状态: {radio.state}")

    print("→ 关闭…")
    await radio.set_state_async(RadioState.OFF)
    await asyncio.sleep(3.0)
    print(f"  状态: {radio.state}")

    print("→ 打开…")
    await radio.set_state_async(RadioState.ON)
    for _ in range(10):
        await asyncio.sleep(1.0)
        if radio.state == RadioState.ON:
            break
    print(f"  状态: {radio.state} (1=On)")

    await asyncio.sleep(3.0)
    try:
        from bleak import BleakScanner
        devs = await BleakScanner.discover(timeout=10.0)
        print(f"\n扫描结果: {len(devs)} 个设备")
        hits = [d for d in devs if d.name and any(
            k in d.name.lower() for k in ("njcuk", "cuktech", "ad1204", "charger", "ultra"))]
        for d in hits:
            rssi = getattr(d, "rssi", None)
            if rssi is None and getattr(d, "advertisement_data", None):
                rssi = d.advertisement_data.rssi
            print(f"  ★ {d.address}  RSSI={rssi}  {d.name}")
        return 0 if devs else 1
    except Exception as exc:
        print(f"[!] 扫描失败: {type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
