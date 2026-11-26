#!/usr/bin/env python3
"""Build a self-contained GitHub year-in-review dashboard.

Reads the files written by fetch_data.py from --data-dir:
  contributions.json, prs-all.json, commits-all.tsv, meta.json

Usage:
  python3 build_dashboard.py --data-dir data --out out/github-year.html
"""
import argparse
import datetime
import json
import math
import statistics
import sys
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo
from html import escape


def parse_args():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data-dir", default="data", help="directory containing the fetched JSON/TSV files")
    p.add_argument("--out", default="out/github-year.html", help="output HTML file")
    p.add_argument("--user", help="GitHub login (overrides meta.json)")
    p.add_argument("--from", dest="date_from", help="start date YYYY-MM-DD (overrides meta.json)")
    p.add_argument("--to", dest="date_to", help="end date YYYY-MM-DD (overrides meta.json)")
    p.add_argument("--tz", help="IANA timezone for PR timing (overrides meta.json)")
    p.add_argument("--title", default="The shape of a year.")
    return p.parse_args()


ARGS = parse_args()
DATA = Path(ARGS.data_dir)
META = {}
if (DATA / "meta.json").exists():
    META = json.loads((DATA / "meta.json").read_text())

try:
    contrib = json.loads((DATA / "contributions.json").read_text())["data"]["user"]["contributionsCollection"]
    prs = json.loads((DATA / "prs-all.json").read_text())
except FileNotFoundError as exc:
    sys.exit(f"Missing input file: {exc.filename}. Run fetch_data.py first.")

days = [d for w in contrib["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
weeks = contrib["contributionCalendar"]["weeks"]

USER = ARGS.user or META.get("user") or "you"
DATE_FROM = ARGS.date_from or META.get("from") or days[0]["date"]
DATE_TO = ARGS.date_to or META.get("to") or days[-1]["date"]
TZ_NAME = ARGS.tz or META.get("tz") or "UTC"
TZ = ZoneInfo(TZ_NAME)
OUT = Path(ARGS.out)
OUT.parent.mkdir(parents=True, exist_ok=True)

def short_date(d):
    return f"{d.strftime('%b')} {d.day}"


def long_date(d):
    return f"{d.strftime('%b')} {d.day}, {d.year}"


FROM_HUMAN = long_date(datetime.date.fromisoformat(DATE_FROM))
TO_HUMAN = long_date(datetime.date.fromisoformat(DATE_TO))
TODAY_HUMAN = long_date(datetime.date.today())


def month_keys_ending(to_date, count=12):
    keys = []
    y, m = to_date.year, to_date.month
    for i in range(count - 1, -1, -1):
        mm, yy = m - i, y
        while mm <= 0:
            mm += 12
            yy -= 1
        keys.append(f"{yy:04d}-{mm:02d}")
    return keys


def month_label(key, index, last):
    d = datetime.date.fromisoformat(key + "-01")
    label = d.strftime("%b")
    if index == 0 or index == last:
        label += f" '{d.strftime('%y')}"
    return label


TO_DATE = datetime.date.fromisoformat(DATE_TO)
month_keys = month_keys_ending(TO_DATE)
month_labels = [month_label(k, i, len(month_keys) - 1) for i, k in enumerate(month_keys)]


def nice_max(v):
    if v <= 10:
        return 10
    exp = 10 ** int(math.floor(math.log10(v)))
    step = max(1, exp // 2)
    return int(math.ceil(v / step) * step)


# ---------- aggregates ----------
def dt(s):
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


merged = [p for p in prs if p["state"] == "MERGED"]
closed = [p for p in prs if p["state"] == "CLOSED"]
opened = [p for p in prs if p["state"] == "OPEN"]

merge_hours = sorted(
    (dt(p["mergedAt"]) - dt(p["createdAt"])).total_seconds() / 3600 for p in merged
)
median_merge = statistics.median(merge_hours) if merge_hours else 0
p90_merge = merge_hours[int(len(merge_hours) * 0.9)] if merge_hours else 0
pr_sizes = [p["additions"] + p["deletions"] for p in prs]
median_pr_size = statistics.median(pr_sizes) if pr_sizes else 0
total_add = sum(p["additions"] for p in prs)
total_del = sum(p["deletions"] for p in prs)
merge_rate = len(merged) / len(prs) * 100 if prs else 0
total_contrib = contrib["contributionCalendar"]["totalContributions"]

pr_repos = Counter(p["repository"]["nameWithOwner"] for p in prs)

commit_file = DATA / "commits-all.tsv"
if not commit_file.exists():
    sys.exit(f"Missing {commit_file}. Run fetch_data.py first.")

commit_rows = []
seen_shas = set()
for line in commit_file.open():
    parts = line.rstrip("\n").split("\t")
    if len(parts) != 4:
        continue
    sha, repo, private, date = parts
    if sha in seen_shas:
        continue
    seen_shas.add(sha)
    commit_rows.append({"sha": sha, "repo": repo, "private": private == "true", "date": date})
if not commit_rows:
    sys.exit(f"No commits in {commit_file}. Run fetch_data.py first.")

commit_repos = Counter(r["repo"] for r in commit_rows)
total_commits = len(commit_rows)
private_commits = sum(1 for r in commit_rows if r["private"])
public_commits = total_commits - private_commits
commits_by_month = Counter(r["date"][:7] for r in commit_rows)
for mk in month_keys:
    commits_by_month.setdefault(mk, 0)

all_repos = set(commit_repos) | set(pr_repos)
both_repos = set(commit_repos) & set(pr_repos)

prs_opened_by_month = Counter(p["createdAt"][:7] for p in prs)
prs_merged_by_month = Counter(p["mergedAt"][:7] for p in merged)

top_month_key = max(month_keys, key=lambda m: commits_by_month.get(m, 0))
top_month_commits = commits_by_month.get(top_month_key, 0)
top_month_prs = prs_opened_by_month.get(top_month_key, 0)
top_month_label = month_labels[month_keys.index(top_month_key)]
top_pr_key = max(month_keys, key=lambda m: prs_opened_by_month.get(m, 0))
top_pr_prs = prs_opened_by_month.get(top_pr_key, 0)
top_pr_label = month_labels[month_keys.index(top_pr_key)]
last4_keys = month_keys[-4:]
last4_prs = sum(prs_opened_by_month.get(m, 0) for m in last4_keys)
last4_share = last4_prs / len(prs) * 100 if prs else 0

counts = [d["contributionCount"] for d in days]
dates = [datetime.date.fromisoformat(d["date"]) for d in days]
active_days = sum(1 for c in counts if c > 0)
busiest_date, busiest_count = max(zip(dates, counts), key=lambda x: x[1])

# longest streak
streak = best = 0
best_start = best_end = None
run_start = None
prev = None
for day, count in zip(dates, counts):
    if count > 0:
        if streak > 0 and prev is not None and (day - prev).days == 1:
            streak += 1
        else:
            streak = 1
            run_start = day
        if streak > best:
            best = streak
            best_start, best_end = run_start, day
    else:
        streak = 0
    prev = day

weekday_contrib = Counter()
for day, count in zip(dates, counts):
    weekday_contrib[day.strftime("%a")] += count

# PR local-time heatmap
pr_local = [
    datetime.datetime.fromisoformat(p["createdAt"].replace("Z", "+00:00")).astimezone(TZ)
    for p in prs
]
pr_matrix = [[0] * 24 for _ in range(7)]
for x in pr_local:
    pr_matrix[x.weekday()][x.hour] += 1
peak_val = max(max(row) for row in pr_matrix)
peak_pos = next((d, h) for d in range(7) for h in range(24) if pr_matrix[d][h] == peak_val)
peak_day = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][peak_pos[0]]
pr_weekday = Counter(x.strftime("%a") for x in pr_local)
mon_wed_share = (pr_weekday["Mon"] + pr_weekday["Wed"]) / len(prs) * 100 if prs else 0
work_hours_share = sum(1 for x in pr_local if 9 <= x.hour <= 15) / len(prs) * 100 if prs else 0
weekend_share = (pr_weekday["Sat"] + pr_weekday["Sun"]) / len(prs) * 100 if prs else 0

# ---------- formatting ----------
def n(n):
    return f"{n:,}"

def esc(s):
    return escape(str(s))

def txt(x, y, s, anchor="start", size=9, opacity=0.62, weight=None, extra=""):
    w = f' font-weight="{weight}"' if weight else ""
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="{size}" '
        f'fill="currentColor" opacity="{opacity}"{w}{extra}>{esc(s)}</text>'
    )

# ---------- monthly combo ----------
def monthly_svg():
    W, H = 700, 252
    L, R, T, B = 46, 668, 32, 202
    max_c = nice_max(max(commits_by_month.get(m, 0) for m in month_keys))
    max_p = nice_max(max(prs_opened_by_month.get(m, 0) for m in month_keys) * 1.2)
    slot = (R - L) / len(month_keys)
    bar_w = min(30, slot * 0.58)
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Commits and pull requests by month">']
    out.append(f"<title>Commits and pull requests by month</title>")
    # grid + axes
    for i in range(5):
        y = T + (B - T) * i / 4
        out.append(f'<line x1="{L}" y1="{y:.1f}" x2="{R}" y2="{y:.1f}" stroke="var(--border, #2b2d34)" stroke-width="1" opacity=".55"/>')
        out.append(txt(L - 8, y + 3, n(round(max_c * (1 - i / 4))), "end", 8.5))
        out.append(txt(R + 8, y + 3, n(round(max_p * (1 - i / 4))), "start", 8.5))
    out.append(txt(L, 14, "commits", "start", 8.5, .45))
    out.append(txt(R + 8, 14, "PRs", "start", 8.5, .45))
    # bars
    for i, (mk, label) in enumerate(zip(month_keys, month_labels)):
        c = commits_by_month[mk]
        p = prs_opened_by_month.get(mk, 0)
        x = L + slot * i + slot / 2
        h = (B - T) * c / max_c
        out.append(
            f'<rect x="{x - bar_w / 2:.1f}" y="{B - h:.1f}" width="{bar_w:.1f}" height="{h:.1f}" rx="3" '
            f'fill="var(--chart-1, #6ea8fe)" opacity=".88"><title>{label}: {n(c)} commits, {p} PRs opened</title></rect>'
        )
        out.append(txt(x, B + 17, label, "middle", 8.3, .6))
    # PR line
    pts = []
    for i, mk in enumerate(month_keys):
        p = prs_opened_by_month.get(mk, 0)
        x = L + slot * i + slot / 2
        y = B - (B - T) * p / max_p
        pts.append((x, y))
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    out.append(f'<polyline points="{poly}" fill="none" stroke="var(--chart-2, #f2b84b)" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>')
    for i, (x, y) in enumerate(pts):
        p = prs_opened_by_month.get(month_keys[i], 0)
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.2" fill="var(--chart-2, #f2b84b)" stroke="var(--card, #17181c)" stroke-width="1.5"><title>{month_labels[i]}: {p} PRs opened</title></circle>')
    # legend
    lx = 240
    out.append(f'<rect x="{lx}" y="7" width="10" height="10" rx="2" fill="var(--chart-1, #6ea8fe)" opacity=".88"/>')
    out.append(txt(lx + 15, 15, "commits", "start", 8.5, .7))
    out.append(f'<line x1="{lx + 82}" y1="12" x2="{lx + 98}" y2="12" stroke="var(--chart-2, #f2b84b)" stroke-width="2.2"/>')
    out.append(f'<circle cx="{lx + 90}" cy="12" r="3" fill="var(--chart-2, #f2b84b)"/>')
    out.append(txt(lx + 104, 15, "PRs opened", "start", 8.5, .7))
    out.append("</svg>")
    return "".join(out)

# ---------- contribution heatmap ----------
def heatmap_svg():
    W, H = 720, 142
    left, top, step, cell = 24, 20, 13, 10.5
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Contribution calendar">']
    out.append(f"<title>Contribution calendar, {FROM_HUMAN} to {TO_HUMAN}</title>")
    # month labels
    last_month = None
    for wi, week in enumerate(weeks):
        ds = week["contributionDays"]
        if not ds:
            continue
        d = datetime.date.fromisoformat(ds[0]["date"])
        key = (d.year, d.month)
        if key != last_month:
            label = d.strftime("%b")
            if d.month == 1:
                label = f"Jan '{d.strftime('%y')}"
            elif d.year == TO_DATE.year and d.month == TO_DATE.month:
                label = f"{d.strftime('%b')} '{d.strftime('%y')}"
            if 0 < wi < len(weeks) - 2:
                out.append(txt(left + wi * step, 10, label, "start", 8.5, .55))
            last_month = key
    # day labels
    for row, name in [(1, "Mon"), (3, "Wed"), (5, "Fri")]:
        out.append(txt(left - 6, top + row * step + 8.2, name, "end", 8, .45))
    # cells
    def level(c):
        if c <= 0: return 0
        if c < 4: return 1
        if c < 9: return 2
        if c < 19: return 3
        return 4
    opac = {1: .22, 2: .42, 3: .68, 4: 1.0}
    for wi, week in enumerate(weeks):
        for d in week["contributionDays"]:
            c = d["contributionCount"]
            row = d["weekday"]
            x = left + wi * step
            y = top + row * step
            fill = "var(--border, #2b2d34)" if c == 0 else "var(--chart-1, #6ea8fe)"
            o = .45 if c == 0 else opac[level(c)]
            label = long_date(datetime.date.fromisoformat(d["date"]))
            out.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell}" height="{cell}" rx="2" '
                f'fill="{fill}" opacity="{o}"><title>{label}: {c} contribution{"s" if c != 1 else ""}</title></rect>'
            )
    # legend
    ly = 124
    out.append(txt(556, ly + 8, "Less", "end", 8, .45))
    for i in range(5):
        o = .45 if i == 0 else opac[i]
        fill = "var(--border, #2b2d34)" if i == 0 else "var(--chart-1, #6ea8fe)"
        out.append(f'<rect x="{566 + i * 13}" y="{ly}" width="10" height="10" rx="2" fill="{fill}" opacity="{o}"/>')
    out.append(txt(566 + 5 * 13 + 3, ly + 8, "More", "start", 8, .45))
    out.append("</svg>")
    return "".join(out)

# ---------- donut ----------
def donut_svg():
    W, H = 210, 156
    cx, cy, r, sw = 72, 76, 54, 17
    total = len(prs)
    if not total:
        return (
            f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="No pull requests">'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="var(--border, #2b2d34)" stroke-width="{sw}" opacity=".45"/>'
            f'{txt(cx, cy + 2, "0", "middle", 23, 1, 650)}'
            f'{txt(cx, cy + 16, "PRs", "middle", 8.5, .55)}</svg>'
        )
    segs = [
        (len(merged), "var(--success, #5fd38d)"),
        (len(closed), "var(--destructive, #f07178)"),
        (len(opened), "var(--warning, #f3b64a)"),
    ]
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Pull request outcomes">']
    out.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="var(--border, #2b2d34)" stroke-width="{sw}" opacity=".45"/>')
    offset = 0.0
    for value, color in segs:
        pct = value / total * 100
        out.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{color}" stroke-width="{sw}" '
            f'pathLength="100" stroke-dasharray="{pct:.3f} {100 - pct:.3f}" '
            f'stroke-dashoffset="{-offset:.3f}" transform="rotate(-90 {cx} {cy})">'
            f'<title>{value} of {total} ({pct:.1f}%)</title></circle>'
        )
        offset += pct
    out.append(txt(cx, cy + 2, f"{merge_rate:.0f}%", "middle", 23, 1, 650))
    out.append(txt(cx, cy + 16, "merged", "middle", 8.5, .55))
    out.append("</svg>")
    return "".join(out)

# ---------- PR timing heatmap ----------
def pr_timing_svg():
    W, H = 440, 152
    left, top, step, cell = 31, 18, 16, 14
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="PRs opened by weekday and hour">']
    out.append("<title>PRs opened by weekday and hour, local time</title>")
    for row, name in enumerate(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]):
        out.append(txt(left - 5, top + row * step + 10.5, name, "end", 8, .5))
    for hour in [0, 6, 12, 18, 23]:
        out.append(txt(left + hour * step + cell / 2, top + 7 * step + 12, f"{hour:02d}", "middle", 8, .45))
    def level(c):
        if c <= 0: return 0
        if c <= 2: return 1
        if c <= 5: return 2
        if c <= 9: return 3
        return 4
    opac = {1: .25, 2: .48, 3: .72, 4: 1.0}
    for d in range(7):
        for h in range(24):
            c = pr_matrix[d][h]
            x = left + h * step
            y = top + d * step
            fill = "var(--border, #2b2d34)" if c == 0 else "var(--chart-2, #f2b84b)"
            o = .35 if c == 0 else opac[level(c)]
            day = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][d]
            out.append(
                f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2" fill="{fill}" opacity="{o}">'
                f'<title>{day} {h:02d}:00 – {h:02d}:59: {c} PR{"s" if c != 1 else ""}</title></rect>'
            )
    out.append("</svg>")
    return "".join(out)

# ---------- repo bars ----------
def repo_bars_svg(items, color, label_max=20):
    W, H = 330, 232
    left_label, bar_x, bar_w, row_h, top = 0, 116, 164, 27, 8
    if not items:
        return (
            f'<svg viewBox="0 0 {W} {H}" role="img">'
            f'{txt(0, 18, "No data in this range.", "start", 9, .55)}</svg>'
        )
    mx = max(v for _, v in items) or 1
    out = [f'<svg viewBox="0 0 {W} {H}" role="img">']
    for i, (repo, value) in enumerate(items):
        y = top + i * row_h
        short = repo.split("/")[-1]
        if len(short) > label_max:
            short = short[: label_max - 1] + "…"
        out.append(
            f'<text x="{left_label}" y="{y + 13}" font-size="9.2" font-weight="500" fill="currentColor" opacity=".8">'
            f'{esc(short)}<title>{esc(repo)}: {n(value)}</title></text>'
        )
        out.append(f'<rect x="{bar_x}" y="{y + 3}" width="{bar_w}" height="12" rx="3" fill="var(--border, #2b2d34)" opacity=".25"/>')
        w = bar_w * value / mx
        if value:
            out.append(f'<rect x="{bar_x}" y="{y + 3}" width="{w:.1f}" height="12" rx="3" fill="{color}" opacity=".9"><title>{esc(repo)}: {n(value)}</title></rect>')
        out.append(txt(W - 2, y + 13, n(value), "end", 9, .55))
    out.append("</svg>")
    return "".join(out)

top_pr = pr_repos.most_common(8)
top_commit = commit_repos.most_common(8)

# ---------- HTML ----------
restricted_contrib = contrib["restrictedContributionsCount"]
streak_sub = (
    f"{short_date(best_start)} – {short_date(best_end)}"
    if best_start and best_end else "—"
)
kpis = [
    (n(total_contrib), "contributions", f"{active_days} active days · {n(restricted_contrib)} private/restricted"),
    (n(total_commits), "authored commits", "all branches, incl. private"),
    (n(len(prs)), "pull requests opened", f"{len(merged)} merged · {merge_rate:.0f}%"),
    (n(len(all_repos)), "repos touched", f"{len(both_repos)} with commits + PRs"),
    (n(private_commits), "private commits", f"{n(public_commits)} public commits"),
    (f"{best} days", "longest streak", streak_sub),
]
kpi_html = "".join(
    f'<div class="kpi"><div class="v">{v}</div><div class="l">{label}</div><div class="s">{sub}</div></div>'
    for v, label, sub in kpis
)

html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  * {{ box-sizing: border-box; }}
  html, body {{ margin: 0; padding: 0; background: var(--background, #0c0d10); }}
  body {{ font-family: var(--font-sans, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif); color: var(--foreground, #ececf0); }}
  .wrap {{ max-width: 760px; margin: 0 auto; padding: 6px 2px 2px; }}
  .eyebrow {{ font-size: 10px; letter-spacing: .14em; text-transform: uppercase; opacity: .5; }}
  h1 {{ font-size: 29px; line-height: 1.08; letter-spacing: -.025em; margin: 6px 0 5px; font-weight: 650; }}
  .sub {{ font-size: 11.5px; opacity: .58; }}
  .kpis {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin: 16px 0 2px; }}
  .kpi {{ background: var(--card, #17181c); border: 1px solid var(--border, #2b2d34); border-radius: var(--radius, 10px); padding: 11px 13px 10px; }}
  .kpi .v {{ font-size: 23px; font-weight: 650; letter-spacing: -.02em; font-variant-numeric: tabular-nums; line-height: 1.1; }}
  .kpi .l {{ font-size: 9.5px; letter-spacing: .09em; text-transform: uppercase; opacity: .5; margin-top: 3px; }}
  .kpi .s {{ font-size: 10px; opacity: .52; margin-top: 5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .panel {{ background: var(--card, #17181c); border: 1px solid var(--border, #2b2d34); border-radius: var(--radius, 10px); padding: 13px 15px 10px; margin-top: 9px; }}
  .panel h2 {{ font-size: 12.5px; margin: 0; font-weight: 600; letter-spacing: -.01em; }}
  .panel .cap {{ font-size: 10px; opacity: .52; margin-top: 2px; }}
  .panel svg {{ display: block; width: 100%; height: auto; margin-top: 7px; }}
  .grid2 {{ display: grid; grid-template-columns: .92fr 1.18fr; gap: 9px; }}
  .grid2 .panel {{ margin-top: 0; }}
  .prlegend {{ display: flex; flex-wrap: wrap; gap: 4px 12px; margin-top: 2px; font-size: 10px; opacity: .75; }}
  .prlegend span {{ display: inline-flex; align-items: center; gap: 5px; }}
  .dot {{ width: 7px; height: 7px; border-radius: 50%; display: inline-block; }}
  .mini {{ font-size: 10px; opacity: .52; margin-top: 3px; }}
  .stats {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin-top: 8px; }}
  .stat {{ border-top: 1px solid var(--border, #2b2d34); padding-top: 6px; }}
  .stat b {{ display: block; font-size: 13.5px; font-weight: 620; letter-spacing: -.01em; }}
  .stat span {{ font-size: 9px; opacity: .5; }}
  .read {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-top: 9px; }}
  .read .panel {{ margin-top: 0; padding: 12px 13px; }}
  .read b {{ font-size: 13px; display: block; letter-spacing: -.01em; }}
  .read p {{ font-size: 10px; opacity: .55; margin: 4px 0 0; line-height: 1.35; }}
  .foot {{ font-size: 9.5px; opacity: .42; line-height: 1.45; margin: 10px 2px 0; }}
  @media (max-width: 620px) {{
    h1 {{ font-size: 24px; }}
    .kpis {{ grid-template-columns: repeat(2, 1fr); }}
    .grid2, .read {{ grid-template-columns: 1fr; }}
    .kpi .s {{ white-space: normal; }}
  }}
</style>
</head>
<body>
<div class="wrap">
  <div class="eyebrow">GitHub · year in review</div>
  <h1>{esc(ARGS.title)}</h1>
  <div class="sub">@{esc(USER)} · {FROM_HUMAN} – {TO_HUMAN} · commits, pull requests, and how the workflow changed</div>

  <div class="kpis">{kpi_html}</div>

  <section class="panel">
    <h2>Commits and pull requests by month</h2>
    <div class="cap">Commits peak in {top_month_label} ({n(top_month_commits)}); PRs peak in {top_pr_label} ({top_pr_prs}).</div>
    {monthly_svg()}
  </section>

  <section class="panel">
    <h2>Contribution calendar</h2>
    <div class="cap">{n(total_contrib)} contributions · {active_days} active days · longest streak {best} days · busiest {short_date(busiest_date)} ({busiest_count})</div>
    {heatmap_svg()}
  </section>

  <div class="grid2" style="margin-top:9px">
    <section class="panel">
      <h2>PR outcomes</h2>
      <div class="cap">{len(prs)} opened · {len(merged)} merged · {len(closed)} closed · {len(opened)} open</div>
      {donut_svg()}
      <div class="prlegend">
        <span><i class="dot" style="background:var(--success, #5fd38d)"></i>{len(merged)} merged</span>
        <span><i class="dot" style="background:var(--destructive, #f07178)"></i>{len(closed)} closed</span>
        <span><i class="dot" style="background:var(--warning, #f3b64a)"></i>{len(opened)} open</span>
      </div>
      <div class="stats">
        <div class="stat"><b>{median_merge*60:.0f} min</b><span>median merge</span></div>
        <div class="stat"><b>{p90_merge*60:.0f} min</b><span>p90 merge</span></div>
        <div class="stat"><b>{n(median_pr_size)}</b><span>median PR lines</span></div>
      </div>
    </section>

    <section class="panel">
      <h2>When you open PRs</h2>
      <div class="cap">Weekday × hour, local time · peak {peak_day} {peak_pos[1]:02d}:00 ({peak_val} PRs)</div>
      {pr_timing_svg()}
      <div class="mini">Mon + Wed = {mon_wed_share:.0f}% of PRs · {work_hours_share:.0f}% open 09:00–15:59 · {weekend_share:.0f}% on weekends</div>
    </section>
  </div>

  <div class="grid2" style="margin-top:9px">
    <section class="panel">
      <h2>PRs by repo</h2>
      <div class="cap">Top 8 of {len(pr_repos)} repos · {n(len(prs))} in total</div>
      {repo_bars_svg(top_pr, "var(--chart-2, #f2b84b)")}
    </section>
    <section class="panel">
      <h2>Commits by repo · public + private</h2>
      <div class="cap">Top 8 of {len(commit_repos)} repos · {n(total_commits)} in total</div>
      {repo_bars_svg(top_commit, "var(--chart-1, #6ea8fe)")}
    </section>
  </div>

  <div class="read">
    <div class="panel">
      <b>{n(top_month_commits)} commits</b>
      <p>{top_month_label}: the biggest commit month, with {top_month_prs} PRs opened.</p>
    </div>
    <div class="panel">
      <b>{n(last4_prs)} PRs</b>
      <p>{last4_share:.0f}% of the year's PRs landed in the last four months.</p>
    </div>
    <div class="panel">
      <b>{median_merge*60:.0f} min median</b>
      <p>{merge_rate:.0f}% of PRs merged. Median time from opening a PR to merging it.</p>
    </div>
  </div>

  <div class="foot">
    Pulled {TODAY_HUMAN}. Commits come from authenticated GitHub search across every branch and private repo ({n(total_commits)}; {n(private_commits)} private). The contribution calendar is GitHub's graph ({n(total_contrib)} contributions; {n(restricted_contrib)} private/restricted); its {n(contrib['totalCommitContributions'])} public default-branch commits explain the lower total. PR times are creation → merge; local time {esc(TZ_NAME)}. Across PRs: {n(total_add)} lines added, {n(total_del)} removed (median {n(median_pr_size)}).
  </div>
</div>
</body>
</html>
"""

OUT.write_text(html)
print(f"wrote {OUT} ({len(html):,} bytes)")
print({
    "contributions": total_contrib,
    "commits_total": total_commits,
    "commits_private": private_commits,
    "commits_public": public_commits,
    "commit_repos": len(commit_repos),
    "prs": len(prs),
    "merged": len(merged),
    "merge_rate": round(merge_rate, 1),
    "median_merge_min": round(median_merge * 60, 1),
    "repos": len(all_repos),
    "active_days": active_days,
    "busiest": (str(busiest_date), busiest_count),
    "streak": (best, str(best_start), str(best_end)),
    "peak_pr": (peak_day, peak_pos[1], peak_val),
})
