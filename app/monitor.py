"""24 小时电压/功率记录。

把四个口的电压、电流、功率按固定间隔写进 CSV，一天一个文件：

    <程序目录>/logs/monitor-20261127.csv

设计要点：
  · 只在会话「就绪」时记录。断线期间不写假数据（宁可留空档），
    所以报告里能用时间戳看出哪段时间没连上。
  · 两台机器可以同时记录（笔记本开着时它记，Mac mini 在笔记本关机后接管），
    每行都带 host 列，合并时不会混。
  · 顺带做过压告警：某个口「没电流却报着高于 5.5V 的电压」，
    或者「死停在 19–21V 且没有任何电流/协议」，都算可疑，
    写进 logs/alerts-YYYYMMDD.csv，并标在 monitor 行的 flag 列上。

用法：
    mon = Monitor()          # 默认 <程序目录>/logs
    mon.start()
    mon.feed(session.phase, session.props, session.ports)   # 随便多久喂一次
    ...
    mon.stop()
"""
from __future__ import annotations

import csv
import logging
import socket
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Optional

log = logging.getLogger("cuktech.monitor")

PORT_IDS = (1, 2, 3, 4)
PORT_NAMES = {1: "C1", 2: "C2", 3: "C3", 4: "A"}
PORT_A_INDEX = 3            # USB-A 是第 4 口
PORT_ENABLE_PIID = 16
MODE_PIID = 5

INTERVAL = 10.0             # 采样间隔（秒）
SAMPLE_MAX_AGE = 45.0       # 快照超过这么久没更新就不记（链路多半断了）
KEEP_DAYS = 180             # 日志保留天数（按天文件，删更早的）

OVP_VOLT = 5.5              # 空载却高于这个电压 → 可疑（正常空载是 0V）
OVP_AMP = 0.05              # 「没电流」的判定阈值（A）
STUCK_VOLT = (19.0, 21.0)   # 死停在这段电压
STUCK_SECS = 60.0           # 持续这么久就算「卡死」

COLUMNS = [
    "ts", "host", "iso", "mode", "mask", "total_w", "flag",
    "c1_v", "c1_a", "c1_w", "c1_p", "c1_on", "c1_st",
    "c2_v", "c2_a", "c2_w", "c2_p", "c2_on", "c2_st",
    "c3_v", "c3_a", "c3_w", "c3_p", "c3_on", "c3_st",
    "a_v", "a_a", "a_w", "a_p", "a_on", "a_st",
]
ALERT_COLUMNS = ["ts", "host", "port", "kind", "voltage", "current", "power", "note"]

MODE_NAMES = {1: "AI智能", 2: "数码生态", 3: "极速单充", 4: "均衡输出"}


def _today() -> datetime:
    return datetime.now()


def _day_path(base: Path, prefix: str, when: Optional[datetime] = None) -> Path:
    d = when or _today()
    return base / f"{prefix}-{d:%Y%m%d}.csv"


def _idle_port(port: dict) -> bool:
    """这个口是「空的」吗？status_raw 是设备在位标志（0 = 没插东西）。

    注意：插着但已经充满的设备会报 20V / 0A，那不是故障 —— 只有「没插设备
    却报着高压」才是充头协议芯片卡死的特征。
    """
    if not port:
        return True
    raw = port.get("status_raw")
    if isinstance(raw, int):
        return raw == 0
    return not port.get("active")


class Monitor:
    """把端口快照落到 CSV 的后台线程。"""

    def __init__(self, base: Optional[Path] = None, interval: float = INTERVAL,
                 keep_days: int = KEEP_DAYS,
                 on_alert: Optional[Callable[[str], None]] = None) -> None:
        self.dir = (Path(base) / "logs") if base is not None else Path.cwd() / "logs"
        self.interval = max(2.0, float(interval))
        self.keep_days = max(1, int(keep_days))
        self.host = socket.gethostname() or "pc"
        self._on_alert = on_alert

        self._lock = threading.Lock()
        self._snap: Optional[tuple[float, str, dict, dict]] = None
        self._last_write = 0.0
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._alert_kind: dict[int, str] = {}
        self._stuck_since: dict[int, float] = {}
        self._pruned_day = ""

        # 给界面看的统计
        self.rows_today = 0
        self.alerts_today = 0
        self.last_ts = ""
        self.peak_v = 0.0
        self.peak_w = 0.0
        self.day = ""

    # ---- 生命周期 -------------------------------------------------
    def start(self) -> None:
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            log.warning("监控日志目录建不了 (%s)：%s", self.dir, exc)
        self._thread = threading.Thread(target=self._loop, name="monitor", daemon=True)
        self._thread.start()
        log.info("监控已启动：每 %.0f 秒记录一次，目录 %s", self.interval, self.dir)

    def stop(self, timeout: float = 3.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout)
            self._thread = None

    # ---- 喂数据 ---------------------------------------------------
    def feed(self, phase: str, props: Optional[dict], ports: Optional[dict]) -> None:
        """把会话的最新状态塞进来（线程安全，调用频率无所谓）。"""
        snap = (
            time.monotonic(),
            str(phase or ""),
            dict(props or {}),
            {int(k): dict(v or {}) for k, v in (ports or {}).items()},
        )
        with self._lock:
            self._snap = snap

    # ---- 状态（给 get_state / 命令行用） ---------------------------
    def status(self) -> dict:
        return {
            "dir": str(self.dir),
            "file": str(_day_path(self.dir, "monitor")),
            "rows": self.rows_today,
            "alerts": self.alerts_today,
            "last": self.last_ts,
            "peak_v": round(self.peak_v, 1),
            "peak_w": round(self.peak_w, 1),
            "interval": self.interval,
        }

    # ---- 内部 -----------------------------------------------------
    def _loop(self) -> None:
        while not self._stop.is_set():
            self._stop.wait(0.5)
            if self._stop.is_set():
                break
            try:
                self._tick()
            except Exception as exc:  # noqa: BLE001
                log.debug("监控采样异常: %s", exc)

    def _tick(self) -> None:
        now = time.monotonic()
        with self._lock:
            snap = self._snap
        if snap is None:
            return
        stamp, phase, props, ports = snap
        if phase != "ready" or (now - stamp) > SAMPLE_MAX_AGE:
            return
        if now - self._last_write < self.interval and self._last_write:
            return
        # 刚连上时属性还没读回来（没有端口掩码），这时的行没有意义，跳过
        if PORT_ENABLE_PIID not in props:
            return
        self._last_write = now
        self._write_row(props, ports)
        self._check_alerts(now, ports)

    def _write_row(self, props: dict, ports: dict) -> None:
        when = _today()
        self._maybe_prune(when)
        path = _day_path(self.dir, "monitor", when)
        new_file = not path.exists()
        mask = props.get(PORT_ENABLE_PIID)
        mask = int(mask) if isinstance(mask, int) else None
        mode = props.get(MODE_PIID)
        mode = int(mode) if isinstance(mode, int) else None

        total = 0.0
        cols: dict[str, Any] = {}
        for idx, piid in enumerate(PORT_IDS):
            key = ("c1", "c2", "c3", "a")[idx]
            p = ports.get(piid) or {}
            v = float(p.get("voltage") or 0.0)
            a = float(p.get("current") or 0.0)
            w = float(p.get("power") or 0.0)
            proto = str(p.get("protocol") or "")
            on = "" if mask is None else int(bool(mask & (1 << idx)))
            total += w
            cols[f"{key}_v"] = f"{v:.2f}"
            cols[f"{key}_a"] = f"{a:.2f}"
            cols[f"{key}_w"] = f"{w:.1f}"
            cols[f"{key}_p"] = proto
            cols[f"{key}_on"] = on
            cols[f"{key}_st"] = p.get("status_raw", "")
            self.peak_v = max(self.peak_v, v)

        self.peak_w = max(self.peak_w, total)
        rows = {
            "ts": when.strftime("%Y-%m-%d %H:%M:%S"),
            "host": self.host,
            "iso": when.isoformat(timespec="seconds"),
            "mode": mode if mode is not None else "",
            "mask": mask if mask is not None else "",
            "total_w": f"{total:.1f}",
            "flag": self._flags(ports),
            **cols,
        }
        try:
            with path.open("a", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=COLUMNS)
                if new_file:
                    writer.writeheader()
                writer.writerow(rows)
        except OSError as exc:
            log.warning("写监控日志失败: %s", exc)
            return
        self.rows_today += 1
        self.last_ts = rows["ts"][11:]

    def _flags(self, ports: dict) -> str:
        """给这一行打标记：OVP=C1 之类。"""
        flags = []
        for piid in PORT_IDS:
            p = ports.get(piid) or {}
            if not _idle_port(p):
                continue
            v = float(p.get("voltage") or 0.0)
            name = PORT_NAMES[piid]
            if v > OVP_VOLT:
                flags.append(f"OVP:{name}")
            elif STUCK_VOLT[0] <= v <= STUCK_VOLT[1]:
                flags.append(f"HOLD:{name}")
        return ";".join(flags)

    def _check_alerts(self, now: float, ports: dict) -> None:
        """状态变化时才记事件，避免每行都刷一条。"""
        for piid in PORT_IDS:
            p = ports.get(piid) or {}
            v = float(p.get("voltage") or 0.0)
            a = float(p.get("current") or 0.0)
            w = float(p.get("power") or 0.0)
            name = PORT_NAMES[piid]
            kind = ""
            note = ""
            if _idle_port(p) and v > OVP_VOLT:
                kind = "OVP"
                note = (f"{name} 没插设备却有 {v:.1f}V，怀疑协议芯片卡在高压"
                        f"（过压风险），建议先拔掉负载并考虑升级固件")
            elif _idle_port(p) and STUCK_VOLT[0] <= v <= STUCK_VOLT[1]:
                since = self._stuck_since.setdefault(piid, now)
                if now - since >= STUCK_SECS:
                    kind = "HOLD"
                    note = (f"{name} 没插设备，电压卡在 {v:.1f}V 已经 {int(now - since)} 秒")
            if not kind:
                self._stuck_since.pop(piid, None)
            if kind == self._alert_kind.get(piid):
                continue
            self._alert_kind[piid] = kind
            if not kind:
                continue
            self._write_alert(piid, kind, v, a, w, note)
            if self._on_alert:
                try:
                    self._on_alert(note)
                except Exception:  # noqa: BLE001
                    pass

    def _write_alert(self, piid: int, kind: str, v: float, a: float, w: float,
                     note: str) -> None:
        when = _today()
        path = _day_path(self.dir, "alerts", when)
        new_file = not path.exists()
        row = {
            "ts": when.strftime("%Y-%m-%d %H:%M:%S"),
            "host": self.host,
            "port": PORT_NAMES[piid],
            "kind": kind,
            "voltage": f"{v:.2f}",
            "current": f"{a:.2f}",
            "power": f"{w:.1f}",
            "note": note,
        }
        try:
            with path.open("a", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=ALERT_COLUMNS)
                if new_file:
                    writer.writeheader()
                writer.writerow(row)
        except OSError as exc:
            log.warning("写告警日志失败: %s", exc)
            return
        self.alerts_today += 1
        log.warning("过压告警：%s", note)

    def _maybe_prune(self, when: datetime) -> None:
        day = f"{when:%Y%m%d}"
        if day == self._pruned_day:
            return
        self._pruned_day = day
        if when.strftime("%H:%M") < "00:30":
            self.rows_today = 0
            self.alerts_today = 0
            self.peak_v = 0.0
            self.peak_w = 0.0
        cutoff = when - timedelta(days=self.keep_days)
        for path in list(self.dir.glob("monitor-*.csv")) + list(self.dir.glob("alerts-*.csv")):
            stamp = path.stem.split("-")[-1]
            try:
                if datetime.strptime(stamp, "%Y%m%d") < cutoff:
                    path.unlink()
                    log.info("清理过期监控日志：%s", path.name)
            except (ValueError, OSError):
                continue
