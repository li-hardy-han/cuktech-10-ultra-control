"""系统托盘图标：程序常驻通知区域，开机自启时不再弹窗。

用法（由 ``app.webui.run`` 调用）::

    tray = Tray(icon_path, "酷态科 10U", actions={"quit": ..., "port_a": ...})
    tray.start()
    ...
    tray.stop()
"""
from __future__ import annotations

import ctypes
import logging
import threading
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger("cuktech.tray")

_user32 = ctypes.windll.user32

SW_HIDE = 0
SW_SHOWNORMAL = 1
SW_RESTORE = 9


def find_window(title: str) -> int:
    """按标题找主窗口句柄（找不到返回 0）。"""
    try:
        return int(_user32.FindWindowW(None, title) or 0)
    except Exception:  # noqa: BLE001
        return 0


def show_window(title: str) -> bool:
    hwnd = find_window(title)
    if not hwnd:
        return False
    _user32.ShowWindow(hwnd, SW_RESTORE)
    _user32.SetForegroundWindow(hwnd)
    return True


def hide_window(title: str) -> bool:
    hwnd = find_window(title)
    if not hwnd:
        return False
    _user32.ShowWindow(hwnd, SW_HIDE)
    return True


def is_visible(title: str) -> bool:
    """面板当前是否显示着（用于「点一下开、再点一下关」）。"""
    hwnd = find_window(title)
    if not hwnd:
        return False
    return bool(_user32.IsWindowVisible(hwnd))


def foreground_window() -> int:
    """当前前台窗口句柄（用于面板失焦自动收起）。"""
    try:
        return int(_user32.GetForegroundWindow() or 0)
    except Exception:  # noqa: BLE001
        return 0


def window_class(hwnd: int) -> str:
    """取窗口类名（判断前台是不是任务栏/通知区域用）。"""
    if not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    try:
        _user32.GetClassNameW(int(hwnd), buf, 256)
    except Exception:  # noqa: BLE001
        return ""
    return buf.value or ""


# 任务栏 / 通知区域的窗口类名：点到这些地方时不要急着收起面板，
# 否则「点托盘图标关闭」会先失焦收起、紧接着托盘点击又把它打开（点了等于没点）。
TASKBAR_CLASSES = {
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "TrayNotifyWnd",
    "NotifyIconOverflowWindow",
    "TopLevelWindowForOverflowXamlIsland",
}


def move_window(hwnd: int, x: int, y: int, w: int, h: int) -> bool:
    """把窗口摆到屏幕坐标 (x, y)，尺寸 w×h（不改变 Z 序）。"""
    if not hwnd:
        return False
    try:
        return bool(_user32.SetWindowPos(int(hwnd), 0, int(x), int(y), int(w), int(h), 0x0004 | 0x0010))
    except Exception:  # noqa: BLE001
        return False


WM_CLOSE = 0x0010


def close_window(title: str) -> bool:
    """让窗口像用户点 × 一样关闭（跨线程安全，走消息队列）。"""
    hwnd = find_window(title)
    if not hwnd:
        return False
    _user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
    return True


def _load_image(icon_path: Optional[str]):
    """把 .ico 读成 PIL 图像；失败返回 None。"""
    if not icon_path:
        return None
    try:
        from PIL import Image

        img = Image.open(icon_path)
        # 注意：必须"先选帧、后 convert"——convert() 之后 ico 帧列表就没了，
        # 之前顺序写反导致一直拿 256px 大图缩到 16px，糊成一团。
        sizes = getattr(img, "ico", None)
        if sizes is not None:
            try:
                avail = [s[0] for s in sizes.sizes()]
                pick = 32 if 32 in avail else min(avail, key=lambda s: abs(s - 32))
                img.size = (pick, pick)
            except Exception:  # noqa: BLE001
                pass
        img = img.convert("RGBA")
        return img
    except Exception as exc:  # noqa: BLE001
        log.warning("托盘图标加载失败: %s", exc)
        return None


class Tray:
    """一个最小的托盘图标：打开界面 / 开关 A 口 / 退出。"""

    def __init__(self, icon_path: Optional[str], window_title: str,
                 on_port_a: Optional[Callable[[bool], None]] = None,
                 on_quit: Optional[Callable[[], None]] = None,
                 tooltip: str = "酷态科 10U",
                 on_show: Optional[Callable[[], None]] = None,
                 on_toggle: Optional[Callable[[], None]] = None):
        self._icon_path = icon_path
        self._title = window_title
        self._on_port_a = on_port_a
        self._on_quit = on_quit
        self._tooltip = tooltip
        self._on_show = on_show
        self._on_toggle = on_toggle
        self._icon = None
        self._thread: Optional[threading.Thread] = None

    # ---------------------------------------------------------------- 菜单动作
    def _toggle(self, *_args) -> None:
        """左键点托盘图标：开着就收起，收着就打开。"""
        open_now = is_visible(self._title)
        log.info("托盘：左键 → %s面板", "收起" if open_now else "打开")
        if self._on_toggle is not None:
            self._on_toggle()
            return
        if open_now:
            self._hide()
        else:
            self._show()

    def _show(self, *_args) -> None:
        if self._on_show is not None:
            self._on_show()
            return
        if not show_window(self._title):
            log.warning("托盘：找不到窗口 %r", self._title)
        else:
            log.info("托盘：显示界面")

    def _hide(self, *_args) -> None:
        hide_window(self._title)

    def hide(self) -> None:
        hide_window(self._title)

    def _port_a(self, on: bool):
        def _handler(*_args) -> None:
            if self._on_port_a is None:
                return
            log.info("托盘：A 口 → %s", "开" if on else "关")
            self._on_port_a(on)
        return _handler

    def _quit(self, *_args) -> None:
        log.info("托盘：退出")
        if self._on_quit is not None:
            self._on_quit()
        if self._icon is not None:
            self._icon.stop()

    # ------------------------------------------------------------------- 生命周期
    def start(self) -> None:
        try:
            import pystray
            from pystray import Menu, MenuItem
        except Exception as exc:  # noqa: BLE001
            log.warning("pystray 不可用，跳过托盘: %s", exc)
            return
        image = _load_image(self._icon_path)
        if image is None:
            log.warning("没有可用的托盘图标，跳过托盘")
            return
        menu = Menu(
            MenuItem("显示 / 隐藏面板", self._toggle, default=True),
            Menu.SEPARATOR,
            MenuItem("A 口：打开", self._port_a(True)),
            MenuItem("A 口：关闭", self._port_a(False)),
            Menu.SEPARATOR,
            MenuItem("退出", self._quit),
        )
        self._icon = pystray.Icon("cuktech10u", image, self._tooltip, menu)
        self._thread = threading.Thread(target=self._icon.run, name="tray", daemon=True)
        self._thread.start()
        log.info("托盘已启动 (%s)", self._tooltip)

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:  # noqa: BLE001
                pass
            self._icon = None
