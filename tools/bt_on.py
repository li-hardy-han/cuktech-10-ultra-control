import asyncio, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from winrt.windows.devices.radios import Radio, RadioState, RadioAccessStatus

async def main():
    radios = await Radio.get_radios_async()
    bt = None
    for r in radios:
        if "蓝牙" in r.name or "Bluetooth" in r.name:
            bt = r
    if not bt:
        print("没找到蓝牙射频"); return
    print("当前状态:", bt.state)
    status = await Radio.request_access_async()
    print("访问请求结果:", status)
    if status == RadioAccessStatus.ALLOWED:
        res = await bt.set_state_async(RadioState.ON)
        print("设置结果:", res)
        await asyncio.sleep(2)
        print("设置后状态:", bt.state)
    else:
        print("系统不允许程序改蓝牙开关（需要用户手动打开）")

asyncio.run(main())
