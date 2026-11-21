"""命令行扫描 BLE，用来确认"这台机器能不能看见充电器"。

用法：
    Cuktech10U.exe --scan 20          # 扫 20 秒
    python main.py --scan 15

结果写进 app.log（无控制台的 --windowed 打包也能看）。
"""
from __future__ import annotations

import asyncio
import logging

log = logging.getLogger("cuktech.scan")

TARGET_MAC = ""          # 自己的设备 MAC，填上后会高亮显示
HINTS = ("njcuk", "cuktech", "ad1204", "charger")


def _radio_on() -> None:
    """蓝牙关着就打开（WinRT Radio，只需一次授权）。"""
    try:
        from winrt.windows.devices.radios import Radio, RadioAccessStatus, RadioState

        async def _go() -> None:
            access = await Radio.request_access_async()
            if access != RadioAccessStatus.ALLOWED:
                log.warning("没有蓝牙访问权限: %s", access)
                return
            for r in await Radio.get_radios_async():
                if int(r.kind) == 3 and r.state != RadioState.ON:      # 3 = Bluetooth
                    log.info("蓝牙是关的，正在打开…")
                    await r.set_state_async(RadioState.ON)

        asyncio.run(_go())
    except Exception as exc:  # noqa: BLE001
        log.debug("打开蓝牙失败（忽略）: %s", exc)


def scan(seconds: float = 20.0) -> int:
    from bleak import BleakScanner

    _radio_on()
    log.info("开始扫描 BLE，持续 %.0f 秒…", seconds)
    found = asyncio.run(BleakScanner.discover(timeout=seconds, return_adv=True))

    rows = []
    for dev, adv in found.values():
        name = dev.name or adv.local_name or ""
        rssi = getattr(adv, "rssi", None)
        rows.append((rssi if rssi is not None else -999, name, dev.address,
                     list(adv.service_uuids or [])))
    rows.sort(reverse=True)

    log.info("共发现 %d 个 BLE 设备", len(rows))
    hit = None
    for rssi, name, addr, uuids in rows[:40]:
        mark = ""
        if addr.upper() == TARGET_MAC:
            mark = "  <== 目标充电器"
            hit = (addr, rssi)
        elif any(h in name.lower() for h in HINTS):
            mark = "  <== 疑似同类设备"
        log.info("  %-18s RSSI=%-5s %-28s %s%s", addr, rssi, name[:28],
                 ",".join(u.split("-")[0] for u in uuids[:3]), mark)

    if hit:
        log.info("结论：能看到目标充电器 %s，RSSI=%s dBm（越接近 0 越强，-60 以内都算近）",
                 hit[0], hit[1])
    else:
        near = [r for r in rows if any(h in r[1].lower() for h in HINTS)]
        if near:
            log.warning("结论：没看到目标 MAC，但看到疑似设备 %s", near[0][2])
        else:
            log.warning("结论：没有看到充电器。可能太远/没通电/没在广播，"
                        "也可能这台机器的蓝牙栈需要复位（关掉再开）")
    return 0
