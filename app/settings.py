"""界面偏好设置（settings.json）。

只保存界面形态相关的三项，不含任何账号、设备凭据或自动化配置。
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

log = logging.getLogger("cuktech.settings")

APP_NAME = "Cuktech10U"
AUTOSTART_FLAG = "--autostart"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

# 第 4 口 = USB-A（PIID 16 的 bit3）
PORT_A_INDEX = 3
PORT_ENABLE_PIID = 16

DEFAULTS = {
    # 界面形态：常驻托盘
    "tray_icon": True,          # 在通知区域显示托盘图标
    "close_to_tray": True,      # 点窗口右上角 × 时收到托盘，而不是退出
    # 面板模式：贴着任务栏右下角弹出的小窗口（无边框、置顶、点到别处就收起）
    "flyout": True,
    # 开机自启（写到 HKCU 的 Run 项，不需要管理员权限）
    "auto_start": False,        # 随 Windows 启动
    "start_minimized": True,    # 自启时不弹面板，只留托盘图标
    # 24 小时记录：每隔多少秒把四口电压/电流/功率写一行 CSV（logs/monitor-*.csv）
    "monitor_interval": 10,
}


def cast(key: str, value):
    """按 DEFAULTS 的类型把值转好（界面上传过来的是字符串）。"""
    default = DEFAULTS.get(key)
    if isinstance(default, bool):
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)
    if isinstance(default, int):
        try:
            return int(value)
        except (TypeError, ValueError):
            return default
    return "" if value is None else str(value).strip()


def base_dir() -> Path:
    """exe 所在目录（打包后）或源码根目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def path() -> Path:
    return base_dir() / "settings.json"


def load() -> dict:
    data = dict(DEFAULTS)
    p = path()
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8-sig"))
            data.update({k: cast(k, v) for k, v in raw.items() if k in DEFAULTS})
        except Exception as exc:  # noqa: BLE001
            log.warning("读取 settings.json 失败: %s", exc)
    return data


def save(settings: dict) -> None:
    try:
        path().write_text(
            json.dumps({k: cast(k, settings.get(k, DEFAULTS[k])) for k in DEFAULTS},
                       ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("写入 settings.json 失败: %s", exc)


# ---- 开机自启 ----------------------------------------------------

def _launch_command() -> str:
    """写进注册表 Run 项的命令行（带 --autostart，让程序知道自己是被自启的）。"""
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}" {AUTOSTART_FLAG}'
    exe = Path(sys.executable).resolve()
    pythonw = exe.with_name("pythonw.exe")          # 无控制台窗口
    if pythonw.exists():
        exe = pythonw
    return f'"{exe}" "{base_dir() / "main.py"}" {AUTOSTART_FLAG}'


def autostart_enabled() -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, APP_NAME)
            return bool(value)
    except FileNotFoundError:
        return False
    except OSError as exc:
        log.debug("读取自启项失败: %s", exc)
        return False


def _points_to_us(value: str) -> bool:
    """注册表里的命令行是不是指向这个程序（源目录 / exe 都算）。"""
    text = str(value or "").lower()
    candidates = []
    try:
        if getattr(sys, "frozen", False):
            candidates.append(str(Path(sys.executable).resolve()))
        else:
            candidates.append(str(base_dir().resolve()))
            candidates.append(str(Path(sys.executable).resolve()))
    except OSError:
        pass
    return any(c.lower() in text for c in candidates if c)


def set_autostart(on: bool) -> bool:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as key:
            if on:
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, _launch_command())
            else:
                # 只删自己写的那条，别把别的副本（或用户手写的）顶掉
                try:
                    current, _ = winreg.QueryValueEx(key, APP_NAME)
                except FileNotFoundError:
                    current = ""
                if current and not _points_to_us(current):
                    log.info("自启项指向别处，保持不动: %s", current)
                    return True
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
        log.info("开机自启 = %s", on)
        return True
    except OSError as exc:
        log.warning("设置开机自启失败: %s", exc)
        return False


def sync_autostart(opts: dict) -> bool:
    """按设置把注册表自启项对齐（程序挪目录/改名后也能修好）。"""
    return set_autostart(bool(opts.get("auto_start")))
