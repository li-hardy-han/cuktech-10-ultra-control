"""冒烟测试：直接调用 webui.Api（JS 桥接层用的同一套方法），验证真机读写。"""
from __future__ import annotations

import json
import logging
import queue
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("bleak").setLevel(logging.WARNING)

from app.session import DeviceSession          # noqa: E402
from app.webui import Api                       # noqa: E402


def load_config() -> dict:
    return json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


def wait_ready(session: DeviceSession, timeout: float = 60.0) -> bool:
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout:
        if session.phase != last:
            last = session.phase
            print(f"  phase -> {session.phase} {session.phase_detail or ''}", flush=True)
        if session.phase == "ready":
            return True
        if session.phase == "stopped":
            return False
        time.sleep(0.3)
    return False


def main() -> int:
    cfg = load_config()
    events: "queue.Queue[tuple]" = queue.Queue(maxsize=4096)
    session = DeviceSession(cfg, events)
    threading.Thread(target=session.start, name="ble", daemon=True).start()

    print("[1] 等待连接 + 认证 …", flush=True)
    if not wait_ready(session):
        print("!! 未能在超时内就绪", flush=True)
        session.request_stop()
        return 1

    api = Api(session)

    print("[2] api.get_state()", flush=True)
    snap = api.get_state()
    print("   phase =", snap["phase"], flush=True)
    print("   device =", snap["device"], flush=True)
    print("   props  =", snap["props"], flush=True)
    for k, v in sorted(snap["ports"].items()):
        print(f"   port {k}: {v}", flush=True)

    print("[3] api.set_prop(6, 2) 息屏时间 5分钟 -> 10分钟", flush=True)
    print("   返回:", api.set_prop(6, 2), flush=True)
    time.sleep(1.2)
    print("   回读后 props[6] =", str(api.get_state()["props"].get("6")), flush=True)

    print("[4] 恢复 props[6] = 1", flush=True)
    print("   返回:", api.set_prop(6, 1), flush=True)
    time.sleep(1.2)
    print("   回读后 props[6] =", str(api.get_state()["props"].get("6")), flush=True)

    print("[5] api.set_timer(1, 15)  C2 倒计时 15 分钟", flush=True)
    print("   返回:", api.set_timer(1, 15), flush=True)
    time.sleep(1.2)
    print("   回读 props[10] =", str(api.get_state()["props"].get("10")), flush=True)
    print("   复位倒计时:", api.set_timer(1, 0), flush=True)

    print("[6] api.press_screen(1) 进入界面 1（只写，无回读）", flush=True)
    print("   返回:", api.press_screen(1), flush=True)

    print("[7] api.set_port_enabled —— 读改写一致性检查（不改实际状态）", flush=True)
    mask = api.get_state()["props"].get("16")
    print("   当前端口掩码 =", mask, flush=True)
    ok = api.set_port_enabled(0, (int(mask) >> 0) & 1)
    time.sleep(1.0)
    print("   以当前值再写一次:", ok, "掩码 =", api.get_state()["props"].get("16"), flush=True)

    session.request_stop()
    time.sleep(1.0)
    print("== DONE ==", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
