"""写入路径测试：通过 DeviceSession.set_prop 改息屏时间 1→2→恢复 1。

验证 GUI 按钮将要走的完整写入链路（submit → set_prop → 回读 → prop 事件）。
"""
import sys
import time
import queue
import json
import asyncio
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from app.session import DeviceSession  # noqa: E402

cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
events = queue.Queue()
sess = DeviceSession(cfg, events)
t = threading.Thread(target=sess.start, daemon=True)
t.start()


def drain(seconds: float, verbose: bool = False) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            while True:
                kind, *payload = events.get_nowait()
                if verbose and kind in ("phase", "log", "prop"):
                    print(" ", kind, *payload)
        except queue.Empty:
            pass
        time.sleep(0.1)


drain(30.0, verbose=True)
print("phase =", sess.phase)
assert sess.phase == "ready", "未就绪"

loop = sess.loop
assert loop is not None


def run(coro):
    return asyncio.run_coroutine_threadsafe(coro, loop).result(timeout=30)


orig = sess.props.get(6)
print(f"\n[1] 当前息屏时间 PIID6 = {orig}")
print("[2] 写入 PIID6 = 2 …")
resp = run(sess.set_prop(6, 2))
print("    resp:", resp)
print("[3] 镜像值 =", sess.props.get(6))
assert sess.props.get(6) == 2, "回读不符"
print("[4] 恢复 PIID6 =", orig, "…")
resp = run(sess.set_prop(6, orig))
print("[5] 镜像值 =", sess.props.get(6))
assert sess.props.get(6) == orig, "恢复失败"
print("\nWRITE PATH PASS")
sess.request_stop()
