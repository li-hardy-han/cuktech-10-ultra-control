"""界面偏好设置（settings.json）。

只保存界面形态相关的三项，不含任何账号、设备凭据或自动化配置。
"""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

log = logging.getLogger("cuktech.settings")

# 第 4 口 = USB-A（PIID 16 的 bit3）
PORT_A_INDEX = 3
PORT_ENABLE_PIID = 16

DEFAULTS = {
    # 界面形态：常驻托盘
    "tray_icon": True,          # 在通知区域显示托盘图标
    "close_to_tray": True,      # 点窗口右上角 × 时收到托盘，而不是退出
    # 面板模式：贴着任务栏右下角弹出的小窗口（无边框、置顶、点到别处就收起）
    "flyout": True,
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
