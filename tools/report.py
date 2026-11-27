"""看 24 小时记录：把 logs/monitor-*.csv 汇总成文本报告，可选画个图 / 导出合并 CSV。

用法：
    python tools/report.py                     # 最近 24 小时（默认）
    python tools/report.py --hours 72          # 最近 3 天
    python tools/report.py --svg out.svg       # 顺手画张电压曲线图
    python tools/report.py --csv merged.csv    # 把多台机器的日志合并成一个文件
    python tools/report.py --dir D:\\other\\logs --dir logs
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

PORTS = (("c1", "C1"), ("c2", "C2"), ("c3", "C3"), ("a", "A"))
FIELDS = ["ts", "host", "iso", "mode", "mask", "total_w", "flag",
          "c1_v", "c1_a", "c1_w", "c1_p", "c1_on", "c1_st",
          "c2_v", "c2_a", "c2_w", "c2_p", "c2_on", "c2_st",
          "c3_v", "c3_a", "c3_w", "c3_p", "c3_on", "c3_st",
          "a_v", "a_a", "a_w", "a_p", "a_on", "a_st"]
MODE_NAMES = {1: "AI智能", 2: "数码生态", 3: "极速单充", 4: "均衡输出"}


def _num(value, default=0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def load(dirs: list[Path], since: datetime) -> list[dict]:
    rows: list[dict] = []
    for d in dirs:
        for path in sorted(d.glob("monitor-*.csv")):
            try:
                with path.open(encoding="utf-8") as fh:
                    for row in csv.DictReader(fh):
                        ts = row.get("ts") or ""
                        try:
                            when = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
                        except ValueError:
                            continue
                        if when < since:
                            continue
                        row["_when"] = when
                        rows.append(row)
            except OSError as exc:
                print(f"读不了 {path}: {exc}", file=sys.stderr)
    rows.sort(key=lambda r: r["_when"])
    return rows


def load_alerts(dirs: list[Path], since: datetime) -> list[dict]:
    out: list[dict] = []
    for d in dirs:
        for path in sorted(d.glob("alerts-*.csv")):
            try:
                with path.open(encoding="utf-8") as fh:
                    for row in csv.DictReader(fh):
                        try:
                            when = datetime.strptime(row.get("ts", ""), "%Y-%m-%d %H:%M:%S")
                        except ValueError:
                            continue
                        if when >= since:
                            row["_when"] = when
                            out.append(row)
            except OSError:
                pass
    out.sort(key=lambda r: r["_when"])
    return out


def _fmt_span(seconds: float) -> str:
    if seconds < 90:
        return f"{seconds:.0f} 秒"
    if seconds < 5400:
        return f"{seconds / 60:.0f} 分钟"
    return f"{seconds / 3600:.1f} 小时"


def report(rows: list[dict], alerts: list[dict], hours: float) -> str:
    if not rows:
        return (f"最近 {hours:g} 小时没有记录。\n"
                "（程序要处于运行状态并且连上充电头才会有数据；\n"
                "  源目录：logs/monitor-YYYYMMDD.csv）")

    span = (rows[-1]["_when"] - rows[0]["_when"]).total_seconds()
    step = span / max(1, len(rows) - 1)
    covered = len(rows) * step
    hosts = sorted({r.get("host") or "?" for r in rows})
    lines = [
        f"记录区间：{rows[0]['_when']:%Y-%m-%d %H:%M:%S} → {rows[-1]['_when']:%Y-%m-%d %H:%M:%S}"
        f"（{_fmt_span(span)}）",
        f"样本：{len(rows)} 条，平均间隔 {step:.0f} 秒，覆盖约 {min(100.0, (len(rows) - 1) * step / max(span, 1) * 100):.0f}%"
        f"  来源机器：{', '.join(hosts)}",
        "",
        f"{'口':<4}{'最高压':>8}{'最高流':>8}{'最高功率':>9}{'能量':>9}   协议/状态",
    ]

    energy = defaultdict(float)
    for r in rows:
        dt = step
        for key, _name in PORTS:
            energy[key] += _num(r.get(f"{key}_w")) * dt / 3600.0

    for key, name in PORTS:
        vs = [_num(r.get(f"{key}_v")) for r in rows]
        amps = [_num(r.get(f"{key}_a")) for r in rows]
        ws = [_num(r.get(f"{key}_w")) for r in rows]
        protos = {r.get(f"{key}_p") or "" for r in rows}
        protos.discard("")
        protos.discard("idle")
        active_ratio = sum(1 for w in ws if w > 0.05) / len(ws) * 100
        proto_txt = "/".join(sorted(protos)) if protos else "-"
        lines.append(
            f"{name:<4}{max(vs):>7.1f}V{max(amps):>7.2f}A{max(ws):>8.1f}W"
            f"{energy[key]:>8.2f}Wh   {proto_txt}（{active_ratio:.0f}% 时间有负载）"
        )

    total_w = [_num(r.get("total_w")) for r in rows]
    total_energy = sum(total_w) * step / 3600.0
    lines += [
        "",
        f"总输出：峰值 {max(total_w):.1f} W，平均 {sum(total_w) / len(total_w):.1f} W，"
        f"累计 {total_energy:.2f} Wh",
    ]

    # 电压分布：看有没有异常高压
    # 只有「这一口没插设备（_st == 0 或空）却还有电压」才算异常；
    # 插着已充满的手机报 20V/0A 是正常的，不能算。
    def _empty(row: dict, key: str) -> bool:
        st = row.get(f"{key}_st")
        return st in ("", None) or _num(st) == 0

    high = [r for r in rows if any(
        _empty(r, k) and _num(r.get(f"{k}_v")) > 5.5 and _num(r.get(f"{k}_a")) <= 0.05
        for k, _ in PORTS)]
    lines.append(f"异常行（空口却有 >5.5V）：{len(high)} 条")
    if high:
        for r in high[:5]:
            detail = ", ".join(f"{name} {_num(r.get(f'{k}_v')):.1f}V"
                               for k, name in PORTS
                               if _empty(r, k) and _num(r.get(f"{k}_v")) > 5.5)
            lines.append(f"   {r['ts']}  {detail or (r.get('flag') or '')}")
        if len(high) > 5:
            lines.append(f"   …还有 {len(high) - 5} 条")

    if alerts:
        lines += ["", f"告警事件：{len(alerts)} 条"]
        for a in alerts[-10:]:
            lines.append(f"   {a['ts']}  {a.get('port')}  {a.get('kind')}  "
                         f"{a.get('voltage')}V/{a.get('current')}A  {a.get('note')}")
        if len(alerts) > 10:
            lines.append(f"   …还有 {len(alerts) - 10} 条")
    else:
        lines += ["", "告警事件：无"]

    # 场景模式 / A 口开关的时间占比
    modes = defaultdict(int)
    for r in rows:
        modes[str(r.get("mode") or "")] += 1
    if modes:
        top = ", ".join(f"{MODE_NAMES.get(int(m) if m.isdigit() else 0, m or '?')}"
                        f" {n * 100 // len(rows)}%" for m, n in
                        sorted(modes.items(), key=lambda kv: -kv[1]))
        lines.append(f"场景模式占比：{top}")
    return "\n".join(lines)


def write_merged(rows: list[dict], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in FIELDS})
    print(f"已写入 {out}（{len(rows)} 行）")


def write_svg(rows: list[dict], out: Path) -> None:
    """手画个简单折线图：四口电压 + 总功率。不依赖 matplotlib。"""
    W, H, PAD = 900, 420, 46
    if len(rows) < 2:
        print("样本太少，画不了图", file=sys.stderr)
        return
    t0 = rows[0]["_when"]
    t1 = rows[-1]["_when"]
    total = max((t1 - t0).total_seconds(), 1.0)

    def x(when: datetime) -> float:
        return PAD + (when - t0).total_seconds() / total * (W - PAD * 2)

    def y(volt: float) -> float:
        return H - PAD - min(volt, 21.0) / 21.0 * (H - PAD * 2)

    colors = {"c1": "#ff6a00", "c2": "#1f7ae0", "c3": "#2fa84f", "a": "#8e44ad"}
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
             f'viewBox="0 0 {W} {H}"><rect width="{W}" height="{H}" fill="#ffffff"/>']
    for volt in (0, 5, 9, 12, 15, 20):
        yy = y(volt)
        parts.append(f'<line x1="{PAD}" y1="{yy:.1f}" x2="{W - PAD}" y2="{yy:.1f}" '
                     f'stroke="#eceef1"/>')
        parts.append(f'<text x="{PAD - 8}" y="{yy + 4:.1f}" font-size="11" fill="#8b9099" '
                     f'text-anchor="end">{volt}V</text>')
    for key, name in PORTS:
        pts = " ".join(f"{x(r['_when']):.1f},{y(_num(r.get(f'{key}_v'))):.1f}" for r in rows)
        parts.append(f'<polyline points="{pts}" fill="none" stroke="{colors[key]}" '
                     f'stroke-width="1.6"/>')
        parts.append(f'<text x="{W - PAD + 4}" y="{y(_num(rows[-1].get(f"{key}_v"))) + 4:.1f}" '
                     f'font-size="11" fill="{colors[key]}">{name}</text>')
    parts.append(f'<text x="{PAD}" y="{H - 14}" font-size="12" fill="#5b6068">'
                 f'{t0:%m-%d %H:%M} → {t1:%m-%d %H:%M}</text>')
    peak = max(_num(r.get("total_w")) for r in rows)
    parts.append(f'<text x="{W - PAD}" y="{H - 14}" font-size="12" fill="#5b6068" '
                 f'text-anchor="end">峰值 {peak:.1f} W</text>')
    parts.append("</svg>")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(parts), encoding="utf-8")
    print(f"图已保存：{out}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="看充电头的 24 小时记录")
    ap.add_argument("--dir", action="append", default=None,
                    help="日志目录，可给多个（默认 ./logs 与程序目录下的 logs）")
    ap.add_argument("--hours", type=float, default=24.0, help="看最近多少小时（默认 24）")
    ap.add_argument("--csv", default=None, help="把结果合并导出成这个 CSV")
    ap.add_argument("--svg", default=None, help="画电压曲线到这个 svg 文件")
    args = ap.parse_args(argv)

    dirs = [Path(d) for d in args.dir] if args.dir else [Path("logs")]
    dirs = [d for d in dirs if d.is_dir()]
    if not dirs:
        print("没找到 logs 目录。先在程序里跑一会儿，或者用 --dir 指定。", file=sys.stderr)
        return 1

    since = datetime.now() - timedelta(hours=args.hours)
    rows = load(dirs, since)
    alerts = load_alerts(dirs, since)
    print(report(rows, alerts, args.hours))
    if args.csv and rows:
        write_merged(rows, Path(args.csv))
    if args.svg and rows:
        write_svg(rows, Path(args.svg))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
