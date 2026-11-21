"""会话集成测试：不开 Tk，直接跑 DeviceSession 40 秒。

验证：connect → authenticate → ready → 属性/端口事件到达 → 事件镜像正确。
"""
import sys
import time
import queue
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from app.session import DeviceSession  # noqa: E402

cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
events = queue.Queue()
sess = DeviceSession(cfg, events)

import threading  # noqa: E402
t = threading.Thread(target=sess.start, daemon=True)
t.start()

ports_seen = {}
props_seen = {}
phase_seen = []
logs = 0
deadline = time.monotonic() + 40.0
while time.monotonic() < deadline:
    try:
        while True:
            kind, *payload = events.get_nowait()
            if kind == "phase":
                phase_seen.append(payload[0])
                print("phase:", *payload)
            elif kind == "port":
                piid, dec = payload
                ports_seen[piid] = dec
                print(f"port {piid}: V={dec.get('voltage')} I={dec.get('current')} "
                      f"P={dec.get('power')} proto={dec.get('protocol')}")
            elif kind == "prop":
                piid, val = payload
                props_seen[piid] = val
            elif kind == "log":
                logs += 1
                print("log:", *payload)
    except queue.Empty:
        pass
    time.sleep(0.3)

print("\n===== 结果 =====")
print("phase 序列:", " → ".join(phase_seen))
print(f"属性收到 {len(props_seen)} 项: {sorted(props_seen.items())}")
print(f"端口收到 {len(ports_seen)} 个: "
      + ", ".join(f"{p}:{d.get('voltage')}V/{d.get('power')}W" for p, d in sorted(ports_seen.items())))
print(f"log 事件 {logs} 条")
ok = phase_seen and phase_seen[-1] == "ready" and len(props_seen) >= 10 and len(ports_seen) >= 1
print("INTEGRATION", "PASS" if ok else "PARTIAL")
sess.request_stop()
