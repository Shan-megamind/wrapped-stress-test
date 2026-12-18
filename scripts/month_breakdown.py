#!/usr/bin/env python3
"""Break one month's monthly-leader results down by plays logged through that month.

Reuses monthly_leader.py's input reader, tie rule and year-end exclusion, so
the totals row always equals that month's row from monthly_leader.py (this
script checks that and exits non-zero if they ever disagree).

For each eligible listener (unique year-end #1), count plays from Jan 1 through
the end of --month (UTC) and place them in a fixed, pre-declared bucket:
    0 | 1-9 | 10-99 | 100-999 | 1,000-9,999 | 10,000+
Per bucket: eligible listeners, calls made, correct calls, abstentions (no plays
/ tie), accuracy = correct / calls, coverage = calls / eligible.

Usage:
  python3.12 scripts/month_breakdown.py data/private/lastfm1k_2008.csv \
      --year 2008 --month 3 --output results/lastfm1k_2008_march_by_plays.csv
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import monthly_leader as ml  # noqa: E402

BUCKETS = [(0, 0, "0"), (1, 9, "1-9"), (10, 99, "10-99"), (100, 999, "100-999"),
           (1000, 9999, "1,000-9,999"), (10000, None, "10,000+")]
COLUMNS = ["plays_through_month", "eligible_listeners", "calls_made", "correct_calls",
           "abstain_no_plays", "abstain_tie", "accuracy_pct", "coverage_pct"]


def bucket_of(n: int) -> str:
    for lo, hi, label in BUCKETS:
        if n >= lo and (hi is None or n <= hi):
            return label
    raise AssertionError(n)


def pct(num: int, den: int) -> str:
    return "" if den == 0 else f"{100 * num / den:.1f}"


def breakdown(plays: list[ml.Play], year: int, month: int) -> dict[str, Counter]:
    through: dict[str, Counter[str]] = {}
    full: dict[str, Counter[str]] = {}
    for p in plays:
        if p.played_at.year != year:
            continue
        full.setdefault(p.listener_id, Counter())[p.artist] += 1
        if p.played_at.month <= month:
            through.setdefault(p.listener_id, Counter())[p.artist] += 1

    groups: dict[str, Counter] = {label: Counter() for _, _, label in BUCKETS}
    for listener, counts in full.items():
        winner = ml.unique_leader(counts)
        if winner is None:
            continue  # year-end tie: excluded, as in monthly_leader.evaluate
        sofar = through.get(listener, Counter())
        g = groups[bucket_of(sum(sofar.values()))]
        g["eligible"] += 1
        if not sofar:
            g["no_plays"] += 1
            continue
        leader = ml.unique_leader(sofar)
        if leader is None:
            g["tie"] += 1
            continue
        g["calls"] += 1
        g["correct"] += leader == winner
    return groups


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", type=Path)
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--month", type=int, required=True, choices=range(1, 13), metavar="1-12")
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args(argv)

    try:
        plays = ml.read_plays(args.input)
    except ml.InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    groups = breakdown(plays, args.year, args.month)
    total = sum(groups.values(), Counter())

    report = ml.evaluate(plays, args.year)
    ref = report.months[args.month - 1]
    got = (total["eligible"], total["calls"], total["correct"], total["no_plays"], total["tie"])
    want = (ref.eligible_listeners, ref.calls_made, ref.correct_calls, ref.no_plays_yet, ref.tied_leaders)
    if got != want:
        print(f"error: breakdown totals {got} disagree with monthly_leader {want}", file=sys.stderr)
        return 1

    rows = []
    for label, g in [*groups.items(), ("all eligible", total)]:
        rows.append([label, g["eligible"], g["calls"], g["correct"], g["no_plays"], g["tie"],
                     pct(g["correct"], g["calls"]), pct(g["calls"], g["eligible"])])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as handle:
        w = csv.writer(handle)
        w.writerow(COLUMNS)
        w.writerows(rows)

    print(f"{args.year}-{args.month:02d} by plays logged Jan 1 through month end (UTC); "
          f"year-end ties excluded: {report.excluded_year_end_tie}")
    print(f"  {'plays':<13}{'eligible':>9}{'calls':>7}{'correct':>8}{'none':>6}{'tie':>5}  {'accuracy':>20}  {'coverage':>20}")
    for r in rows:
        acc = f"{r[3]}/{r[2]} = {r[6]}%" if r[6] else f"{r[3]}/{r[2]} = —"
        cov = f"{r[2]}/{r[1]} = {r[7]}%" if r[7] else f"{r[2]}/{r[1]} = —"
        print(f"  {r[0]:<13}{r[1]:>9}{r[2]:>7}{r[3]:>8}{r[4]:>6}{r[5]:>5}  {acc:>20}  {cov:>20}")
    print(f"\n  written to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
