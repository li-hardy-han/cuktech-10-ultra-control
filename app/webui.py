"""酷态科 10U 控制台 — 新版界面（WebView2 / pywebview）。

界面用 HTML+CSS 实现（贴近米家 App 的观感），Python 侧只负责：
- 持有 DeviceSession（BLE 线程）
- 暴露 JS 可调用的 API（pywebview js_api）
- 把会话事件推给页面（window.pushEvent）
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import queue
import threading
import time
from pathlib import Path
from typing import Any, Optional

import webview

from . import memtune
from . import monitor as monitor_mod
from . import settings
from . import tray as tray_mod
from . import xlogin
from .session import DeviceSession, PORT_NAMES, SETTING_PIIDS, CAP_PIIDS, PORT_PIIDS
from .session import _radio_toggle_sync

log = logging.getLogger("cuktech.webui")


def _ui_dir() -> Path:
    """界面文件目录（兼容 PyInstaller 单文件解包后的 _MEIPASS）。"""
    import sys
    base = getattr(sys, "_MEIPASS", None)
    if base:
        cand = Path(base) / "app" / "ui"
        if cand.is_dir():
            return cand
    return Path(__file__).resolve().parent / "ui"


def _icon_path() -> Optional[str]:
    """窗口图标：官方 logo 的 ico（透明背景）。"""
    import sys
    roots = []
    base = getattr(sys, "_MEIPASS", None)
    if base:
        roots.append(Path(base) / "assets")
    roots.append(Path(__file__).resolve().parent.parent / "assets")
    for root in roots:
        ico = root / "cuktech.ico"
        if ico.is_file():
            return str(ico)
    return None


UI_DIR = _ui_dir()

TIMER_PIIDS = {0: 9, 1: 10, 2: 11, 3: 12}
PORT_ENABLE_PIID = 16

PHASE_TEXT = {
    "idle": "未连接",
    "connecting": "连接中…",
    "authenticating": "认证中…",
    "ready": "已连接",
    "reconnecting": "重连中…",
    "stopped": "已停止",
}

# 面板（flyout）模式下的共享状态：页面上的「收起」按钮 → 隐藏窗口
_PANEL: dict[str, Any] = {"flyout": False, "collapse": None}
# 24 小时记录器（run() 里创建；Api.get_state 只读它的统计）
_MON: Optional["monitor_mod.Monitor"] = None


def _work_area() -> tuple[int, int, int, int]:
    """主屏工作区（已排除任务栏），返回 (left, top, right, bottom)。"""
    import ctypes
    from ctypes import wintypes

    rect = wintypes.RECT()
    try:
        ok = ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
        if ok:
            return rect.left, rect.top, rect.right, rect.bottom
    except Exception as exc:  # noqa: BLE001
        log.debug("读取工作区失败: %s", exc)
    return 0, 0, 1920, 1040


class Api:
    """暴露给页面的接口。

    注意：pywebview 会把 js_api 对象的公有属性递归序列化给 JS，
    因此会话对象必须用私有名（_session）保存，否则它会在
    DeviceSession → ctrl → BleakClient 上疯狂报错。
    """

    def __init__(self, session: DeviceSession, opts: dict | None = None) -> None:
        self._session = session
        self._opts = opts if opts is not None else settings.load()
        # 登录（米家扫码 / 浏览器）——没 config.json 时页面靠它拿凭据
        self._login = xlogin.LoginManager(
            settings.base_dir() / "config.json",
            on_event=self._on_login_event,
        )
        # 用设置里的值对齐注册表（换了机器 / 挪了目录也能修好自启项）
        try:
            settings.sync_autostart(self._opts)
        except Exception as exc:  # noqa: BLE001
            log.debug("同步开机自启失败: %s", exc)

    # ---- 登录 -----------------------------------------------------
    def _on_login_event(self, state: str, message: str) -> None:
        log.info("登录状态: %s %s", state, message)
        if state != "ready":
            return
        st = self._login.status()
        cfg = st.get("config") or {}
        if not cfg.get("mac") or not cfg.get("token"):
            return
        sess = self._session
        if sess is None:
            return
        changed = (sess.config.get("mac") != cfg.get("mac")
                   or sess.config.get("token") != cfg.get("token"))
        # 换设备/首次登录：把凭据灌进会话，下一轮就会用它建链
        sess.config.clear()
        sess.config.update(cfg)
        if sess.phase == "ready" and changed:
            sess.request_reconnect()
        log.info("已载入设备凭据: %s (%s)", cfg.get("name"), cfg.get("mac"))

    def login_start(self, mode: str = "qr") -> dict:
        try:
            return self._login.start("browser" if mode == "browser" else "qr")
        except Exception as exc:  # noqa: BLE001
            log.warning("启动登录失败: %s", exc)
            return self._login.status()

    def login_status(self) -> dict:
        return self._login.status()

    def login_pick(self, did) -> dict:
        try:
            return self._login.pick(str(did))
        except Exception as exc:  # noqa: BLE001
            log.warning("选择设备失败: %s", exc)
            return self._login.status()

    def login_cancel(self) -> dict:
        try:
            return self._login.cancel()
        except Exception as exc:  # noqa: BLE001
            log.warning("取消登录失败: %s", exc)
            return self._login.status()

    # ---- 24 小时记录 -----------------------------------------------
    def open_logs(self) -> bool:
        """在资源管理器里打开记录文件夹。"""
        mon = _MON
        if mon is None:
            return False
        try:
            mon.dir.mkdir(parents=True, exist_ok=True)
            os.startfile(str(mon.dir))      # noqa: S606  (Windows 专用)
            return True
        except Exception as exc:  # noqa: BLE001
            log.warning("打开记录文件夹失败: %s", exc)
            return False

    # ---- 状态快照 -------------------------------------------------
    def get_state(self) -> dict[str, Any]:
        s = self._session
        if s is None:                       # 会话没起来（测试/启动失败）时也要能回状态
            return {
                "phase": "stopped",
                "detail": "会话未启动",
                "device": {}, "props": {}, "ports": {},
                "settings": dict(self._opts),
                "login": self._login.status(),
                "monitor": _MON.status() if _MON is not None else {},
                "flyout": bool(_PANEL.get("flyout")),
            }
        return {
            "phase": s.phase,
            "detail": s.phase_detail,
            "device": dict(s.device_info),
            "props": {str(k): v for k, v in s.props.items()},
            "ports": {str(k): dict(v) for k, v in s.ports.items()},
            "settings": dict(self._opts),
            "login": self._login.status(),
            "monitor": _MON.status() if _MON is not None else {},
            "flyout": bool(_PANEL.get("flyout")),
        }

    # ---- 设置 -----------------------------------------------------
    def set_setting(self, key, value) -> dict:
        key = str(key)
        if key not in settings.DEFAULTS:
            return dict(self._opts)
        self._opts[key] = settings.cast(key, value)
        settings.save(self._opts)
        log.info("设置 %s = %s", key, self._opts[key])
        if key == "auto_start":
            settings.sync_autostart(self._opts)
        return dict(self._opts)

    # ---- 写入 -----------------------------------------------------
    def _call(self, coro, timeout: float = 25.0):
        sess = self._session
        if sess.phase != "ready" or sess.loop is None or sess.ctrl is None:
            return None
        try:
            fut = asyncio.run_coroutine_threadsafe(coro, sess.loop)
            return fut.result(timeout)
        except Exception as exc:  # noqa: BLE001
            log.warning("命令执行失败: %s", exc)
            return None

    def set_prop(self, piid, value) -> bool:
        try:
            piid, value = int(piid), int(value)
        except (TypeError, ValueError):
            return False
        resp = self._call(self._session.set_prop(piid, value))
        return resp is not None

    def press_screen(self, index) -> bool:
        return self.set_prop(14, int(index))

    def set_port_enabled(self, index, on) -> bool:
        index = int(index)
        mask = self._session.props.get(PORT_ENABLE_PIID)
        if not isinstance(mask, int):
            return False
        bit = 1 << index
        new = (mask | bit) if on else (mask & ~bit)
        if new == mask:
            return True
        return self.set_prop(PORT_ENABLE_PIID, new)

    def set_timer(self, index, minutes) -> bool:
        piid = TIMER_PIIDS.get(int(index))
        if piid is None:
            return False
        return self.set_prop(piid, int(minutes))

    # ---- 维护动作 -------------------------------------------------
    def reconnect(self) -> bool:
        self._session.request_reconnect()
        return True

    def radio_reset(self) -> bool:
        threading.Thread(target=_radio_toggle_sync, daemon=True).start()
        return True

    def collapse(self) -> bool:
        """面板模式：页面上的「收起」按钮 → 把窗口藏回任务栏。"""
        cb = _PANEL.get("collapse")
        if cb is not None:
            cb()
            return True
        return False

    # ---- 调试 -----------------------------------------------------
    def log(self, msg: str) -> bool:
        log.info("UI: %s", msg)
        return True


async def _ensure_mask(sess) -> int | None:
    """拿到端口启用掩码（PIID 16），拿不到就主动读一次。"""
    mask = sess.props.get(settings.PORT_ENABLE_PIID)
    if isinstance(mask, int):
        return mask
    try:
        await sess.get_properties([settings.PORT_ENABLE_PIID])
    except Exception as exc:  # noqa: BLE001
        log.warning("读取端口掩码失败: %s", exc)
        return None
    mask = sess.props.get(settings.PORT_ENABLE_PIID)
    return mask if isinstance(mask, int) else None


def _pump_events(events: "queue.Queue[tuple]", window,
                 session: Optional[DeviceSession] = None,
                 mon: Optional["monitor_mod.Monitor"] = None) -> None:
    """把会话事件转成页面调用；顺手把最新状态喂给 24 小时记录。"""
    while True:
        try:
            ev = events.get(timeout=0.5)
        except queue.Empty:
            ev = None
        if mon is not None and session is not None:
            try:
                mon.feed(session.phase, session.props, session.ports)
            except Exception:  # noqa: BLE001
                pass
        if ev is None:
            continue
        kind = ev[0]
        try:
            if kind == "phase":
                payload = {"kind": "phase", "value": ev[1], "detail": ev[2] if len(ev) > 2 else ""}
            elif kind == "prop":
                payload = {"kind": "prop", "piid": ev[1], "value": ev[2]}
            elif kind == "port":
                payload = {"kind": "port", "piid": ev[1], "value": ev[2]}
            elif kind == "device":
                payload = {"kind": "device", "value": ev[1]}
            elif kind == "toast":
                payload = {"kind": "toast", "value": ev[1]}
            else:
                continue
            if not _PANEL.get("live", True):
                continue        # 面板收起时不必推给页面：省 CPU，也让内存真能回收掉
            window.evaluate_js(f"window.pushEvent({json.dumps(payload, ensure_ascii=False)})")
        except Exception:  # noqa: BLE001
            pass


def _set_port_now(session: DeviceSession, index: int, on: bool) -> None:
    """在 BLE 线程上立刻设置某个端口（托盘菜单用）。"""
    if session.phase != "ready" or session.loop is None:
        log.info("托盘动作跳过：设备未连接（phase=%s）", session.phase)
        return

    async def _do() -> None:
        mask = await _ensure_mask(session)
        if mask is None:
            return
        bit = 1 << index
        target = (mask | bit) if on else (mask & ~bit)
        if target == mask:
            log.info("托盘：端口 %s 已经是%s状态", index, "开" if on else "关")
            return
        await session.set_prop(settings.PORT_ENABLE_PIID, target)
        log.info("托盘：端口 %s → %s (mask %s → %s)",
                 index, "开" if on else "关", mask, target)

    try:
        asyncio.run_coroutine_threadsafe(_do(), session.loop).result(10.0)
    except Exception as exc:  # noqa: BLE001
        log.warning("托盘动作失败: %s", exc)


def run(config: dict, *, autostart: bool = False) -> None:
    events: "queue.Queue[tuple]" = queue.Queue(maxsize=4096)
    session = DeviceSession(config, events)
    opts = settings.load()
    api = Api(session, opts)

    window_title = str(config.get("name") or "酷态科 10U")
    use_tray = bool(opts.get("tray_icon", True))
    # 开机自启时不弹面板，只在托盘里待着
    start_minimized = bool(autostart and opts.get("start_minimized", True))

    # 面板模式：贴着任务栏右下角的小窗（无边框 / 置顶 / 失焦自动收起）
    flyout = bool(opts.get("flyout", True))
    _PANEL["flyout"] = flyout
    _PANEL["live"] = True       # 面板是否在前台：收起后就不再往页面推事件
    win_w, win_h = 432, 900
    win_x = win_y = None
    if flyout:
        _left, _top, right, bottom = _work_area()
        win_w = max(360, min(404, right - _left - 40))
        win_h = max(480, min(704, bottom - _top - 40))
        win_x = right - win_w - 14
        win_y = bottom - win_h - 8
        log.info("面板模式：%sx%s @ (%s, %s)", win_w, win_h, win_x, win_y)

    window = webview.create_window(
        window_title,
        str(UI_DIR / "index.html"),
        js_api=api,
        width=win_w,
        height=win_h,
        min_size=(360, 480),
        background_color="#f4f5f7",
        resizable=not flyout,
        frameless=flyout,
        on_top=flyout,
        hidden=start_minimized and use_tray,
        minimized=start_minimized and not use_tray,
        x=win_x,
        y=win_y,
    )

    state = {"quitting": False}
    panel = {"visible": False, "shown_at": 0.0, "armed": False,
             "hidden_at": 0.0, "hidden_by_focus": False}

    # 内存：面板收起来之后把工作集交还系统（WebView2 平时三四百 MB，闲着不该占着）
    trimmer = memtune.Trimmer(delay=3.0, repeat=90.0)
    if start_minimized:
        trimmer.hidden()
        _PANEL["live"] = False    # 开机就躲在托盘里：一开始就别让页面轮询

    # 24 小时记录：面板收起来也照记（托盘常驻场景才是主要用途）
    global _MON
    _MON = monitor_mod.Monitor(settings.base_dir(),
                               interval=float(opts.get("monitor_interval") or 10.0))
    mon = _MON
    mon.start()

    def _keep_foreground() -> None:
        """刚弹出来时尽量把焦点抢过来（抢到之前不做失焦收起，避免一显示就自己消失）。"""
        for _ in range(8):
            time.sleep(0.12)
            hwnd = tray_mod.find_window(window_title)
            if not hwnd:
                continue
            if tray_mod.foreground_window() == hwnd:
                panel["armed"] = True
                return
            tray_mod.show_window(window_title)
        log.debug("面板未获得焦点，失焦收起暂不启用")

    def _align_panel() -> None:
        """按窗口真实尺寸把面板贴到任务栏右侧（DPI 缩放后尺寸会和请求值略有出入）。"""
        import ctypes
        from ctypes import wintypes

        hwnd = tray_mod.find_window(window_title)
        if not hwnd:
            return
        rect = wintypes.RECT()
        if not ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return
        w = rect.right - rect.left
        h = rect.bottom - rect.top
        left, top, right, bottom = _work_area()
        tray_mod.move_window(hwnd, right - w - 12, bottom - h - 8, w, h)

    def _show_panel() -> None:
        hwnd = tray_mod.find_window(window_title)
        if not hwnd:
            log.warning("托盘：找不到窗口 %r", window_title)
            return
        if flyout:
            _align_panel()
        tray_mod.show_window(window_title)
        _PANEL["live"] = True
        panel["visible"] = True
        panel["shown_at"] = time.monotonic()
        panel["armed"] = False
        panel["hidden_by_focus"] = False
        try:
            window.evaluate_js("window.setPaused && window.setPaused(false)")
        except Exception:  # noqa: BLE001
            pass
        trimmer.shown()          # 显示期间不回收，免得展开卡顿
        log.info("面板：显示")
        threading.Thread(target=_keep_foreground, name="panel-focus", daemon=True).start()

    def _hide_panel(by_focus: bool = False) -> None:
        tray_mod.hide_window(window_title)
        _PANEL["live"] = False
        panel["visible"] = False
        panel["armed"] = False
        panel["hidden_at"] = time.monotonic()
        panel["hidden_by_focus"] = by_focus
        try:                     # 让页面把 2 秒轮询停掉，收回来的内存才不会被摸热
            window.evaluate_js("window.setPaused && window.setPaused(true)")
        except Exception:  # noqa: BLE001
            pass
        trimmer.hidden()         # 收起 3 秒后回收内存
        log.info("面板：收起")

    def _toggle_panel() -> None:
        """托盘左键：开着的收起来，收着的打开（点一下开、再点一下关）。"""
        if panel["visible"] and tray_mod.is_visible(window_title):
            _hide_panel()
            return
        # 刚才是「点托盘 → 失焦收起」的话，这一次点击本来就是"关"，不要再弹出来
        if panel["hidden_by_focus"] and time.monotonic() - panel["hidden_at"] < 1.0:
            log.info("托盘：这次点击就是收起，不再重新弹出")
            return
        _show_panel()

    _PANEL["collapse"] = _hide_panel
    _PANEL["toggle"] = _toggle_panel

    def _no_taskbar() -> None:
        """把面板设成工具窗口：不占任务栏按钮、不进 Alt+Tab。

        否则点托盘后会多出一个"应用"（任务栏上那段窗口按钮），
        小面板在任务栏留个按钮既多余、也容易和真正的应用混在一起。
        """
        import ctypes

        hwnd = tray_mod.find_window(window_title)
        if not hwnd:
            return
        GWL_EXSTYLE = -20
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_APPWINDOW = 0x00040000
        u = ctypes.windll.user32
        get_long = getattr(u, "GetWindowLongPtrW", u.GetWindowLongW)
        set_long = getattr(u, "SetWindowLongPtrW", u.SetWindowLongW)
        try:
            style = int(get_long(hwnd, GWL_EXSTYLE))
            new = (style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
            if new == style:
                return
            was_visible = bool(u.IsWindowVisible(hwnd))
            if was_visible:  # 改扩展样式要让 shell 重新识别，先藏一下
                tray_mod.hide_window(window_title)
            set_long(hwnd, GWL_EXSTYLE, new)
            if was_visible:
                tray_mod.show_window(window_title)
            log.info("面板：已设为工具窗口（不出现在任务栏/Alt+Tab）")
        except Exception as exc:  # noqa: BLE001
            log.warning("设置工具窗口失败: %s", exc)

    def _fg_is_ours(hwnd: int) -> bool:
        """前台窗口是不是本进程自己的（托盘图标的消息窗口也属于本进程）。"""
        import ctypes

        pid = ctypes.c_ulong()
        ctypes.windll.user32.GetWindowThreadProcessId(int(hwnd), ctypes.byref(pid))
        return int(pid.value) == os.getpid()

    def _watch_focus() -> None:
        """面板模式下点到别处就收起（点托盘图标不收起，交给左键开关处理）。"""
        while not state["quitting"]:
            time.sleep(0.3)
            if not flyout or not panel["visible"]:
                continue
            if time.monotonic() - panel["shown_at"] < 0.8:
                continue
            hwnd = tray_mod.find_window(window_title)
            fg = tray_mod.foreground_window()
            if hwnd and fg == hwnd:
                panel["armed"] = True
            elif panel["armed"] and hwnd and fg and fg != hwnd:
                # 点任务栏 / 点托盘图标时不要抢着收起：托盘左键自己会把面板关掉，
                # 这里先收起再被托盘打开，就会出现"点一下又弹回来"。
                if _fg_is_ours(fg) or tray_mod.window_class(fg) in tray_mod.TASKBAR_CLASSES:
                    continue
                log.info("面板失焦 → 收起")
                _hide_panel(by_focus=True)

    def _start_session() -> None:
        t = threading.Thread(target=session.start, name="ble-session", daemon=True)
        t.start()
        _pump_events(events, window, session, mon)

    threading.Thread(target=_start_session, name="event-pump", daemon=True).start()

    icon = _icon_path()
    if icon:
        log.info("窗口图标: %s", icon)
    else:
        log.warning("未找到 assets/cuktech.ico，使用默认图标")

    tray = None
    if use_tray:
        def _on_quit() -> None:
            log.info("从托盘退出")
            state["quitting"] = True
            if not tray_mod.close_window(window_title):
                try:
                    window.destroy()
                except Exception:  # noqa: BLE001
                    pass

        tray = tray_mod.Tray(
            icon,
            window_title,
            on_port_a=lambda on: _set_port_now(session, settings.PORT_A_INDEX, on),
            on_quit=_on_quit,
            tooltip="酷态科 10U",
            on_show=_show_panel,
            on_toggle=_toggle_panel,
        )

        def _on_closing() -> bool:
            if state["quitting"] or not opts.get("close_to_tray", True):
                return True
            log.info("窗口关闭 → 收到托盘（程序继续后台运行）")
            _hide_panel()
            return False

        window.events.closing += _on_closing

    def _after_start() -> None:
        if flyout:
            _no_taskbar()
            _align_panel()

            def _delayed_align() -> None:
                # WebView2 挂上去之后窗口尺寸才稳定，隔一会儿再对齐两次
                for _ in range(3):
                    time.sleep(1.2)
                    _no_taskbar()   # 窗口刚建时可能还取不到句柄，这里再试
                    _align_panel()

            threading.Thread(target=_delayed_align, name="panel-align", daemon=True).start()
        if tray is not None:
            tray.start()
        if flyout and not start_minimized:
            _show_panel()
        elif start_minimized:
            # 开机自启且不弹面板：等页面加载好就把轮询停掉
            def _pause_page() -> None:
                time.sleep(2.0)
                try:
                    window.evaluate_js("window.setPaused && window.setPaused(true)")
                except Exception:  # noqa: BLE001
                    pass

            threading.Thread(target=_pause_page, name="panel-pause", daemon=True).start()
        if flyout:
            threading.Thread(target=_watch_focus, name="panel-focus", daemon=True).start()

    trimmer.start()
    memtune.browser_args()          # 必须在 webview.start() 之前
    webview.start(debug=False, icon=icon, func=_after_start)
    trimmer.stop()
    try:
        mon.stop()
    except Exception:  # noqa: BLE001
        pass
    if tray is not None:
        tray.stop()
    session.request_stop()

