"""酷态科 10 号 Ultra 控制台 — tkinter 界面。

主线程跑 Tk + after() 轮询事件队列；BLE 会话在后台线程。
布局（自上而下）：
  状态栏（设备名/固件/连接状态）
  四口电参数卡片（C1/C2/C3/A：电压/电流/功率/协议）
  场景模式 / 显示界面（PIID14）/ 语言
  息屏设置（息屏时间 PIID6 / 空闲息屏 PIID19 / 方向锁 PIID20）
  端口开关（PIID16 位掩码）
  倒计时（PIID9-12 分钟数）
  USB-A 小电流（PIID15）
  日志框
"""
from __future__ import annotations

import logging
import queue
import threading
import tkinter as tk
from tkinter import ttk, scrolledtext
from pathlib import Path
from typing import Optional

from app.session import DeviceSession, PORT_NAMES, PORT_PIIDS

log = logging.getLogger("cuktech.gui")

# —— 显示用取值表（与参考实现 cli.py SET_COMMANDS 一致）——
MODE_LABELS = {1: "AI 智能模式", 2: "数码生态(Apple)", 3: "单口模式", 4: "均衡模式"}
SCREEN_LABELS = {1: "5 分钟", 2: "10 分钟", 3: "30 分钟", 4: "常亮(不息屏)", 5: "1 分钟"}
LANG_LABELS = {0: "English", 1: "中文"}
GOTO_LABELS = {1: "界面 1", 2: "界面 2", 3: "界面 3", 4: "界面 4", 5: "界面 5"}
ONOFF = {0: "关", 1: "开"}
TIMER_PORTS = {9: "C1", 10: "C2", 11: "C3", 12: "A"}

BG = "#14161a"
BG_CARD = "#1e2229"
FG = "#e8eaed"
FG_DIM = "#9aa0a6"
ACCENT = "#4fc3f7"
OK = "#66bb6a"
WARN = "#ffb74d"
ERR = "#ef5350"

PORT_KEYS = {1: "c1", 2: "c2", 3: "c3", 4: "a"}


class App(tk.Tk):
    def __init__(self, config: dict):
        super().__init__()
        self.config_data = config
        self.title(f"酷态科 10 号 Ultra 控制台 — {config.get('name', '')}")
        self.geometry("900x860")
        self.configure(bg=BG)
        self.minsize(820, 700)

        self.events: "queue.Queue[tuple]" = queue.Queue()
        self.session: Optional[DeviceSession] = None
        self.ble_thread: Optional[threading.Thread] = None
        self.caps: dict[str, dict] = {}

        self._build_style()
        self._build_ui()
        self.after(100, self._poll_events)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._start_session()

    # ------------------------------------------------------------------
    # 样式
    # ------------------------------------------------------------------
    def _build_style(self) -> None:
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background=BG, foreground=FG, fieldbackground=BG_CARD)
        style.configure("Card.TLabelframe", background=BG_CARD, foreground=FG)
        style.configure("Card.TLabelframe.Label", background=BG_CARD,
                        foreground=ACCENT, font=("Microsoft YaHei UI", 10, "bold"))
        style.configure("TFrame", background=BG_CARD)
        style.configure("Root.TFrame", background=BG)
        style.configure("TLabel", background=BG_CARD, foreground=FG,
                        font=("Microsoft YaHei UI", 10))
        style.configure("Dim.TLabel", background=BG_CARD, foreground=FG_DIM)
        style.configure("Big.TLabel", background=BG_CARD, foreground=FG,
                        font=("Consolas", 13, "bold"))
        style.configure("TButton", background="#2b313a", foreground=FG,
                        font=("Microsoft YaHei UI", 9))
        style.map("TButton", background=[("active", "#3a414c")])
        style.configure("TCombobox", fieldbackground=BG_CARD, background=BG_CARD,
                        foreground=FG, arrowcolor=FG)
        style.configure("TCheckbutton", background=BG_CARD, foreground=FG)
        style.map("TCheckbutton", background=[("active", BG_CARD)])
        self.option_add("*TCombobox*Listbox.background", BG_CARD)
        self.option_add("*TCombobox*Listbox.foreground", FG)
        self.option_add("*TCombobox*Listbox.selectBackground", ACCENT)

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        outer = ttk.Frame(self, style="Root.TFrame")
        outer.pack(fill="both", expand=True, padx=10, pady=8)

        # 状态栏
        top = ttk.Frame(outer, style="Root.TFrame")
        top.pack(fill="x")
        self.lbl_status = tk.Label(top, text="● 未连接", font=("Microsoft YaHei UI", 11, "bold"),
                                   bg=BG, fg=FG_DIM, anchor="w")
        self.lbl_status.pack(side="left")
        self.lbl_device = tk.Label(top, text="", font=("Microsoft YaHei UI", 9),
                                   bg=BG, fg=FG_DIM, anchor="e")
        self.lbl_device.pack(side="right")

        # 端口卡片
        pf = ttk.LabelFrame(outer, text=" 实时功率 ", style="Card.TLabelframe")
        pf.pack(fill="x", pady=(8, 4), ipady=6)
        self.port_cards: dict[int, dict] = {}
        cols = ("接口", "电压 V", "电流 A", "功率 W", "协议", "状态")
        for i, piid in enumerate(PORT_PIIDS):
            card = ttk.Frame(pf)
            card.grid(row=0, column=i, padx=6, pady=2, sticky="nsew", ipadx=8)
            pf.columnconfigure(i, weight=1)
            name = PORT_NAMES[piid]
            tk.Label(card, text=name, font=("Consolas", 15, "bold"),
                     bg=BG_CARD, fg=ACCENT).pack()
            v = tk.Label(card, text="--.- V", font=("Consolas", 13), bg=BG_CARD, fg=FG)
            v.pack(anchor="w", padx=6)
            c = tk.Label(card, text="--.- A", font=("Consolas", 11), bg=BG_CARD, fg=FG_DIM)
            c.pack(anchor="w", padx=6)
            p = tk.Label(card, text="--.- W", font=("Consolas", 12, "bold"),
                         bg=BG_CARD, fg=WARN)
            p.pack(anchor="w", padx=6)
            proto = tk.Label(card, text="—", font=("Microsoft YaHei UI", 9),
                             bg=BG_CARD, fg=FG_DIM)
            proto.pack(anchor="w", padx=6)
            st = tk.Label(card, text="空闲", font=("Microsoft YaHei UI", 9),
                          bg=BG_CARD, fg=FG_DIM)
            st.pack(anchor="w", padx=6)
            self.port_cards[piid] = {"v": v, "c": c, "p": p, "proto": proto, "st": st}

        # 控制
        cf = ttk.LabelFrame(outer, text=" 控制 ", style="Card.TLabelframe")
        cf.pack(fill="x", pady=4, ipady=4)

        row1 = ttk.Frame(cf)
        row1.pack(fill="x", padx=8, pady=3)
        ttk.Label(row1, text="场景模式:").pack(side="left")
        self.cmb_mode = self._combo(row1, [MODE_LABELS[v] for v in sorted(MODE_LABELS)],
                                    self._on_mode)
        ttk.Label(row1, text="  语言:").pack(side="left")
        self.cmb_lang = self._combo(row1, [LANG_LABELS[v] for v in sorted(LANG_LABELS)],
                                    self._on_lang)

        row2 = ttk.Frame(cf)
        row2.pack(fill="x", padx=8, pady=3)
        ttk.Label(row2, text="息屏时间:").pack(side="left")
        self.cmb_screen = self._combo(row2, [SCREEN_LABELS[v] for v in sorted(SCREEN_LABELS)],
                                      self._on_screen)
        ttk.Label(row2, text="  空闲息屏:").pack(side="left")
        self.cmb_idle = self._combo(row2, [ONOFF[v] for v in (1, 0)], self._on_idle)
        ttk.Label(row2, text="  方向锁:").pack(side="left")
        self.cmb_orient = self._combo(row2, [ONOFF[v] for v in (1, 0)], self._on_orient)

        row3 = ttk.Frame(cf)
        row3.pack(fill="x", padx=8, pady=3)
        ttk.Label(row3, text="USB-A 小电流:").pack(side="left")
        self.cmb_usba = self._combo(row3, [ONOFF[v] for v in (1, 0)], self._on_usba)

        # 显示界面切换（PIID14，只写）
        row4 = ttk.Frame(cf)
        row4.pack(fill="x", padx=8, pady=(3, 6))
        ttk.Label(row4, text="显示界面:").pack(side="left")
        self.cmb_goto = self._combo(row4, [GOTO_LABELS[v] for v in sorted(GOTO_LABELS)],
                                    self._on_goto)
        ttk.Label(row4, text="（写入后请看屏幕确认是否切换）",
                  style="Dim.TLabel").pack(side="left", padx=6)

        # 端口开关
        row5 = ttk.Frame(cf)
        row5.pack(fill="x", padx=8, pady=3)
        ttk.Label(row5, text="端口开关:").pack(side="left")
        self.port_vars: dict[int, tk.BooleanVar] = {}
        for piid in PORT_PIIDS:
            var = tk.BooleanVar(value=True)
            cb = ttk.Checkbutton(row5, text=PORT_NAMES[piid], variable=var,
                                 command=lambda p=piid: self._on_port_toggle(p))
            cb.pack(side="left", padx=6)
            self.port_vars[piid] = var

        # 倒计时
        tf = ttk.LabelFrame(outer, text=" 倒计时 (分钟, 0=关闭) ", style="Card.TLabelframe")
        tf.pack(fill="x", pady=4, ipady=4)
        self.timer_entries: dict[int, ttk.Combobox] = {}
        for i, piid in enumerate((9, 10, 11, 12)):
            ttk.Label(tf, text=f"{TIMER_PORTS[piid]} 口:").grid(
                row=0, column=i * 2, padx=(10, 2), pady=2)
            cmb = ttk.Combobox(tf, values=["0", "5", "15", "30", "45", "60", "120"],
                               width=5, state="readonly")
            cmb.grid(row=0, column=i * 2 + 1, pady=2)
            cmb.bind("<<ComboboxSelected>>", lambda e, p=piid: self._on_timer(p))
            self.timer_entries[piid] = cmb
        for i in range(8):
            tf.columnconfigure(i, weight=1)

        # 日志
        lf = ttk.LabelFrame(outer, text=" 日志 ", style="Card.TLabelframe")
        lf.pack(fill="both", expand=True, pady=4)
        self.txt_log = scrolledtext.ScrolledText(
            lf, height=8, bg="#101216", fg="#c5c9cf", insertbackground=FG,
            font=("Consolas", 9), state="disabled", relief="flat")
        self.txt_log.pack(fill="both", expand=True, padx=4, pady=4)

    def _combo(self, parent, values, on_select) -> ttk.Combobox:
        cmb = ttk.Combobox(parent, values=values, state="readonly", width=14)
        cmb.pack(side="left", padx=4)
        cmb.bind("<<ComboboxSelected>>", lambda e: on_select())
        return cmb

    # ------------------------------------------------------------------
    # 会话管理
    # ------------------------------------------------------------------
    def _start_session(self) -> None:
        self.session = DeviceSession(self.config_data, self.events)
        self.ble_thread = threading.Thread(target=self.session.start, daemon=True,
                                           name="ble-session")
        self.ble_thread.start()

    def _on_close(self) -> None:
        if self.session:
            self.session.request_stop()
        self.after(300, self.destroy)

    # ------------------------------------------------------------------
    # 事件处理（GUI 线程）
    # ------------------------------------------------------------------
    def _poll_events(self) -> None:
        try:
            while True:
                kind, *payload = self.events.get_nowait()
                handler = {
                    "phase": self._ev_phase,
                    "device": self._ev_device,
                    "port": self._ev_port,
                    "prop": self._ev_prop,
                    "caps": self._ev_caps,
                    "log": self._ev_log,
                }.get(kind)
                if handler:
                    handler(*payload)
        except queue.Empty:
            pass
        self.after(120, self._poll_events)

    def _ev_phase(self, phase: str, detail: str) -> None:
        text, color = {
            "idle": ("● 未连接", FG_DIM),
            "connecting": ("● 连接中…", WARN),
            "authenticating": ("● 认证中…", WARN),
            "ready": ("● 已连接", OK),
            "reconnecting": ("● 重连中…", WARN),
            "stopped": ("● 已停止", ERR),
        }.get(phase, ("● " + phase, FG_DIM))
        if phase == "reconnecting" and detail:
            text += f" ({detail})"
        self.lbl_status.config(text=text, fg=color)

    def _ev_device(self, info: dict) -> None:
        parts = [info.get("name", ""), info.get("model", ""),
                 f"固件 {info.get('fw', '')}" if info.get("fw") else ""]
        self.lbl_device.config(text="  ·  ".join(p for p in parts if p))

    def _ev_port(self, piid: int, dec: dict) -> None:
        card = self.port_cards.get(piid)
        if not card:
            return
        active = dec.get("active")
        v, c, p = dec.get("voltage", 0.0), dec.get("current", 0.0), dec.get("power", 0.0)
        card["v"].config(text=f"{v:.1f} V")
        card["c"].config(text=f"{c:.1f} A")
        card["p"].config(text=f"{p:.1f} W")
        card["proto"].config(text=str(dec.get("protocol", "—")))
        card["st"].config(
            text="使用中" if active else "空闲",
            fg=OK if active else FG_DIM)

    def _ev_prop(self, piid: int, value) -> None:
        if value is None:
            return
        if piid == 5:
            self._set_combo(self.cmb_mode, MODE_LABELS.get(value))
        elif piid == 6:
            self._set_combo(self.cmb_screen, SCREEN_LABELS.get(value))
        elif piid == 13:
            self._set_combo(self.cmb_lang, LANG_LABELS.get(value))
        elif piid == 15:
            self._set_combo(self.cmb_usba, ONOFF.get(value))
        elif piid == 19:
            self._set_combo(self.cmb_idle, ONOFF.get(value))
        elif piid == 20:
            self._set_combo(self.cmb_orient, ONOFF.get(value))
        elif piid == 16:
            mask = int(value) & 0x0F
            for i, piid_p in enumerate(PORT_PIIDS):
                self.port_vars[piid_p].set(bool(mask & (1 << i)))
        elif piid in self.timer_entries:
            self.timer_entries[piid].set(str(value))

    def _ev_caps(self, piid: int, caps: dict) -> None:
        self.caps.update(caps)

    def _ev_log(self, msg: str) -> None:
        self.txt_log.config(state="normal")
        self.txt_log.insert("end", msg + "\n")
        self.txt_log.see("end")
        self.txt_log.config(state="disabled")

    def _set_combo(self, cmb: ttk.Combobox, label: Optional[str]) -> None:
        if label and cmb.get() != label:
            cmb.set(label)

    # ------------------------------------------------------------------
    # 命令下发
    # ------------------------------------------------------------------
    def _submit_set(self, piid: int, value: int, label: str) -> None:
        if not self.session or self.session.phase != "ready":
            self._ev_log("未连接，无法下发")
            return
        self._ev_log(f"→ {label} = {value}")

        async def job():
            await self.session.set_prop(piid, value)

        assert self.session.loop is not None
        asyncio_run_in(self.session.loop, job())

    def _on_mode(self) -> None:
        label = self.cmb_mode.get()
        val = next((v for v, l in MODE_LABELS.items() if l == label), None)
        if val is not None:
            self._submit_set(5, val, "场景模式")

    def _on_lang(self) -> None:
        label = self.cmb_lang.get()
        val = next((v for v, l in LANG_LABELS.items() if l == label), None)
        if val is not None:
            self._submit_set(13, val, "语言")

    def _on_screen(self) -> None:
        label = self.cmb_screen.get()
        val = next((v for v, l in SCREEN_LABELS.items() if l == label), None)
        if val is not None:
            self._submit_set(6, val, "息屏时间")

    def _on_idle(self) -> None:
        label = self.cmb_idle.get()
        val = 1 if label == "开" else 0
        self._submit_set(19, val, "空闲息屏")

    def _on_orient(self) -> None:
        label = self.cmb_orient.get()
        val = 1 if label == "开" else 0
        self._submit_set(20, val, "方向锁")

    def _on_usba(self) -> None:
        label = self.cmb_usba.get()
        val = 1 if label == "开" else 0
        self._submit_set(15, val, "USB-A 小电流")

    def _on_goto(self) -> None:
        label = self.cmb_goto.get()
        val = next((v for v, l in GOTO_LABELS.items() if l == label), None)
        if val is not None:
            self._submit_set(14, val, "显示界面")

    def _on_port_toggle(self, piid: int) -> None:
        # 位掩码：读当前镜像 → 改位 → 写回
        cur = self.session.props.get(16, 0x0F) if self.session else 0x0F
        bit = {1: 0, 2: 1, 3: 2, 4: 3}[piid]
        new = (cur | (1 << bit)) if self.port_vars[piid].get() else (cur & ~(1 << bit))
        self._submit_set(16, new, f"端口开关 {PORT_NAMES[piid]} (掩码 0x{new:02X})")

    def _on_timer(self, piid: int) -> None:
        try:
            val = int(self.timer_entries[piid].get())
        except ValueError:
            return
        self._submit_set(piid, val, f"{TIMER_PORTS[piid]} 口倒计时")


def asyncio_run_in(loop, coro) -> None:
    """把协程投到 BLE 线程的事件循环。"""
    import asyncio
    asyncio.run_coroutine_threadsafe(coro, loop)
