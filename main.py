"""酷态科 10 号 Ultra 控制台 — 入口。

用法: python main.py  或双击 run.bat
读取项目根目录 config.json（由 tools/login.py 二维码登录生成）。
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

REQUIRED = ("mac", "token")


def alert(msg: str) -> None:
    """弹窗提示（兼容 --windowed 打包，无控制台）。"""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, msg, "酷态科 10U 控制台", 0x10)
    except Exception:  # noqa: BLE001
        print(msg)
        try:
            input("按回车退出…")
        except EOFError:
            pass


def app_dir() -> Path:
    """exe 所在目录（PyInstaller 打包后）或源码根目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return ROOT


def load_config() -> dict:
    """读 config.json；没有就返回空字典，由界面走登录流程。"""
    cfg_path = app_dir() / "config.json"
    if not cfg_path.exists():
        logging.info("没有 config.json，进入登录流程")
        return {}
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        logging.warning("config.json 读取失败: %s", exc)
        return {}
    missing = [k for k in REQUIRED if not cfg.get(k)]
    if missing:
        logging.warning("config.json 缺少字段: %s", ", ".join(missing))
        return {}
    return cfg


def setup_logging() -> None:
    """同时输出到控制台和 app.log（关机时到底发生了什么，事后能查）。"""
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s")

    def _handler(path_log) -> logging.Handler:
        h = logging.handlers.RotatingFileHandler(
            path_log, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
        h.setFormatter(fmt)
        return h

    try:
        root.addHandler(_handler(app_dir() / "app.log"))
    except Exception:  # noqa: BLE001
        pass
    if sys.stderr is not None:          # --windowed 打包时没有 stderr
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)


def main() -> None:
    setup_logging()
    cfg = load_config()
    autostart = "--autostart" in sys.argv
    logging.info("启动: autostart=%s argv=%s", autostart, sys.argv[1:])

    if "--scan" in sys.argv:
        from app import scancli
        idx = sys.argv.index("--scan")
        secs = 20.0
        if len(sys.argv) > idx + 1:
            try:
                secs = float(sys.argv[idx + 1])
            except ValueError:
                pass
        scancli.scan(secs)
    elif "--tk" in sys.argv:
        from app.gui import App
        App(cfg).mainloop()
    else:
        from app import webui
        webui.run(cfg, autostart=autostart)


if __name__ == "__main__":
    main()
