"""连接测试：连上充电器，枚举 GATT，读取设备信息（无需 token）。

用法:  python tools/probe.py [MAC]
"""
import asyncio
import logging
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.cuktech_ble.controller import CuktechBLEController

DEFAULT_MAC = os.environ.get("CUKTECH_DEVICE_MAC", "")


async def main(mac: str) -> int:
    logging.basicConfig(level=logging.INFO, format="    [%(name)s] %(message)s")
    ctrl = CuktechBLEController(mac)
    try:
        print(f"[*] 连接 {mac} ...")
        await ctrl.connect()
        print(f"[+] 已连接！MTU={ctrl._mtu}")

        print("\n[*] GATT 服务:")
        for svc in ctrl.client.services:
            print(f"  Service {svc.uuid}  [{svc.description}]")
            for ch in svc.characteristics:
                print(f"    Char {ch.uuid}  [{', '.join(ch.properties)}]")

        print("\n[*] 读取设备信息（无需认证）...")
        await ctrl.read_device_info()
        print(f"    型号: {ctrl.device_model or '(未读到)'}")
        print(f"    固件: {ctrl.firmware_version or '(未读到)'}")

        print("\n[+] 连接测试通过 ✔")
        return 0
    except Exception as exc:
        print(f"\n[!] 失败: {type(exc).__name__}: {exc}")
        return 1
    finally:
        try:
            await ctrl.disconnect()
        except Exception:
            pass


if __name__ == "__main__":
    mac = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_MAC
    sys.exit(asyncio.run(main(mac)))
