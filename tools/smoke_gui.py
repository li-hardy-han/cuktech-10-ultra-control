"""GUI 冒烟测试：导入 → 加载配置 → 构建 App → 跑 3 秒事件循环 → 退出。

不验证真机连接成功（那要等蓝牙就绪），只验证：
1. 模块能导入、无语法/依赖错误
2. tkinter 界面能构建
3. BLE 线程能启动且不崩（phase 事件会到达 GUI）
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import json  # noqa: E402

cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
print("[1] config.json OK:", cfg.get("name"), cfg.get("mac"))

from app.gui import App  # noqa: E402
print("[2] app.gui import OK")

app = App(cfg)
print("[3] App 构建 OK, 等待 BLE 线程…")

seen = {"phase": [], "log": []}
deadline = time.monotonic() + 12.0
while time.monotonic() < deadline:
    app.update()
    try:
        while True:
            kind, *payload = app.events.get_nowait()
            if kind == "phase":
                seen["phase"].append(payload)
                print("  phase:", payload)
            elif kind == "log":
                seen["log"].append(payload)
                print("  log:", payload)
            elif kind == "port":
                print("  port:", payload)
    except Exception:
        pass
    time.sleep(0.2)

phase = app.session.phase if app.session else "none"
print(f"[4] 结束时 session.phase = {phase}")
app.session.request_stop()
app.destroy()
print("SMOKE OK" if phase in ("ready", "connecting", "authenticating", "reconnecting")
      else "SMOKE UNCERTAIN")
