import asyncio, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from winrt.windows.devices.radios import Radio, RadioState, RadioAccessStatus
from winrt.windows.devices.enumeration import DeviceInformation

async def main():
    radios = await Radio.get_radios_async()
    if not radios:
        print("未发现任何射频设备（Radio API 返回空）")
    for r in radios:
        try:
            name = r.name
        except Exception:
            name = "?"
        try:
            kind = str(r.kind)
        except Exception:
            kind = "?"
        print(f"  {name:45s} kind={kind:35s} state={r.state}")

asyncio.run(main())
