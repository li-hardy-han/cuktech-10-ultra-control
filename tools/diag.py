"""底层诊断：抓真实的命令通道字节流，弄清握手时序。

用法:  python tools/diag.py
"""
import asyncio
import json
import logging
import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.cuktech_ble.controller import CuktechBLEController
from src.cuktech_ble.protocol import CHAR_CMD_SEND, CHAR_CMD_RECV, SIID_CHARGER

CONFIG_PATH = os.path.join(ROOT, "config.json")
TAPS = []


def tap(name, queue):
    def handler(sender, data):
        TAPS.append((time.monotonic(), name, bytes(data)))
        print(f"      <{name}> {bytes(data).hex(' ')}")
        try:
            queue.put_nowait(bytes(data))
        except Exception:
            pass
    return handler


def clear_taps():
    TAPS.clear()


async def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="    [%(name)s] %(message)s")
    cfg = json.load(open(CONFIG_PATH, encoding="utf-8"))
    ctrl = CuktechBLEController(cfg["mac"], bytes.fromhex(cfg["token"]))
    try:
        await ctrl.connect()
        await ctrl.read_device_info()
        print(f"[+] 固件 {ctrl.firmware_version}")
        ok = await ctrl.authenticate()
        print(f"[+] 认证: {ok}\n")
        if not ok:
            return 2

        # 接管两个通道的通知，边打印边入队
        await ctrl.client.start_notify(CHAR_CMD_SEND, tap("send", ctrl._notify_queues["cmd_send"]))
        await ctrl.client.start_notify(CHAR_CMD_RECV, tap("recv", ctrl._notify_queues["cmd_recv"]))

        print("\n=== 实验 1：手工两段式握手（GET PIID 5）===")
        ctrl._clear_queue("cmd_send")
        ctrl._clear_queue("cmd_recv")
        clear_taps()

        plain = ctrl._build_miot_tlv(1, SIID_CHARGER, 5, None)
        print(f"  明文: {plain.hex(' ')}")
        enc = ctrl._encrypt(plain)
        print(f"  密文: {enc.hex(' ')}  (len={len(enc)})")

        print("\n  >>> 写头部 00 00 00 00 01 00")
        await ctrl.client.write_gatt_char(
            CHAR_CMD_SEND, bytes([0x00, 0x00, 0x00, 0x00, 0x01, 0x00]), response=False)
        await asyncio.sleep(1.5)
        print(f"  (1.5s 内收到 {len(TAPS)} 帧)")

        print("\n  >>> 写数据帧 01 00 + 密文")
        await ctrl.client.write_gatt_char(
            CHAR_CMD_SEND, bytes([0x01, 0x00]) + enc, response=False)
        await asyncio.sleep(3.0)
        print(f"  (累计 {len(TAPS)} 帧)")

        print("\n=== 实验 2：直接调 controller.send_miot_command(GET PIID 5) ===")
        clear_taps()
        res = await ctrl.send_miot_command(SIID_CHARGER, 5)
        print(f"  结果: {res}")

        print("\n=== 实验 3：GET PIID 13（语言）===")
        clear_taps()
        res = await ctrl.send_miot_command(SIID_CHARGER, 13)
        print(f"  结果: {res}")
        return 0
    except Exception as exc:
        print(f"\n[!] 异常: {type(exc).__name__}: {exc}")
        import traceback
        traceback.print_exc()
        return 1
    finally:
        try:
            await ctrl.disconnect()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
