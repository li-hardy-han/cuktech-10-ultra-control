"""内存优化：收紧 WebView2 的启动参数，并在面板收起后回收工作集。

为什么需要：界面是 WebView2（Chromium 内核），一挂上就是 6 个进程、三四百 MB。
可这个程序 99% 的时间只是待在托盘里，界面根本没显示——那些内存留着是浪费。
这里做两件事：

1. `browser_args()`：在 `webview.start()` 之前调用，给 WebView2 传一些
   "别预读、别更新、别上报崩溃" 的参数，少开几个后台进程。
2. `Trimmer`：面板收起一段时间后，把本进程（含 WebView2 子进程）的工作集
   交还系统（EmptyWorkingSet）。页面数据仍在，下次展开会按需换回内存，
   代价是第一次展开慢一点点。面板显示期间绝不动它，避免卡顿。

实测（面板收起状态，工作集）：417 MB → 12 MB。
"""
from __future__ import annotations

import ctypes
import logging
import os
import threading
import time
from ctypes import wintypes
from typing import Iterable

log = logging.getLogger("cuktech.memtune")

# WebView2 认可的附加命令行参数（pywebview 已经塞了自己的一小段，这里是追加）
_BROWSER_ARGS = " ".join([
    "--disable-breakpad",              # 不要崩溃转储进程（省一个进程）
    "--disable-crash-reporter",
    "--disable-component-update",      # 不做后台组件更新
    "--disable-background-networking",  # 不跑后台联网任务
    "--disable-sync",
    "--no-first-run",
    "--js-flags=--max-old-space-size=64",   # 页面堆上限，防止 JS 堆无限涨
])

PROCESS_SET_QUOTA = 0x0100
PROCESS_QUERY_INFORMATION = 0x0400
TH32CS_SNAPPROCESS = 0x00000002


class _PROCESSENTRY32(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", ctypes.c_char * 260)]


def browser_args() -> None:
    """给 WebView2 追加启动参数；必须在 webview.start() 之前调用。"""
    try:
        cur = os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "")
        if "--disable-breakpad" in cur:      # 已经设过就不重复加
            return
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = (
            (cur + " " + _BROWSER_ARGS).strip()
        )
        log.info("WebView2 附加参数：%s", _BROWSER_ARGS)
    except Exception as exc:                 # noqa: BLE001
        log.debug("设置 WebView2 参数失败: %s", exc)


def _snapshot() -> list[tuple[int, int]]:
    """返回 [(pid, ppid), ...]。"""
    k32 = ctypes.windll.kernel32
    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap in (0, -1):
        return []
    entry = _PROCESSENTRY32()
    entry.dwSize = ctypes.sizeof(_PROCESSENTRY32)
    out: list[tuple[int, int]] = []
    try:
        ok = k32.Process32First(snap, ctypes.byref(entry))
        while ok:
            out.append((int(entry.th32ProcessID), int(entry.th32ParentProcessID)))
            ok = k32.Process32Next(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return out


def _descendants(root: int) -> list[int]:
    procs = _snapshot()
    keep = {root}
    changed = True
    while changed:
        changed = False
        for pid, ppid in procs:
            if ppid in keep and pid not in keep:
                keep.add(pid)
                changed = True
    return list(keep)


def _trim(pid: int) -> bool:
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_QUERY_INFORMATION, False, pid)
    if not h:
        return False
    try:
        return bool(ctypes.windll.psapi.EmptyWorkingSet(h))
    finally:
        k32.CloseHandle(h)


class Trimmer:
    """面板收起后回收内存；显示时立刻停手。"""

    def __init__(self, delay: float = 3.0, repeat: float = 90.0,
                 roots: Iterable[int] | None = None) -> None:
        self._delay = delay
        self._repeat = repeat
        self._roots = list(roots) if roots else [os.getpid()]
        self._hidden = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.trims = 0
        self.last_trim = 0.0

    # ---- 外部接口 -------------------------------------------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, name="mem-trim", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def hidden(self) -> None:
        """面板收起了（飞窗失焦 / 最小化 / 启动即隐藏）。"""
        self._hidden.set()

    def shown(self) -> None:
        """面板显示了：不要回收，免得展开时卡。"""
        self._hidden.clear()

    def trim_now(self) -> int:
        pids: list[int] = []
        for root in self._roots:
            pids.extend(_descendants(root))
        n = 0
        for pid in dict.fromkeys(pids):      # 去重；保留顺序不重要
            if _trim(pid):
                n += 1
        self.trims += 1
        self.last_trim = time.time()
        if n:
            log.info("已回收内存：%d 个进程的工作集交还系统", n)
        return n

    # ---- 内部 -----------------------------------------------------
    def _loop(self) -> None:
        next_at: float | None = None
        while not self._stop.wait(0.5):
            if not self._hidden.is_set():
                next_at = None
                continue
            now = time.monotonic()
            if next_at is None:
                next_at = now + self._delay
            elif now >= next_at:
                try:
                    self.trim_now()
                except Exception as exc:      # noqa: BLE001
                    log.debug("回收内存失败: %s", exc)
                next_at = now + self._repeat
