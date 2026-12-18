#!/usr/bin/env python3
"""Build the versioned, aggregate-only JSON the dashboard reads.

Inputs (git-ignored, produced by the reproducible backtest commands in README):
  results/lastfm1k_2008_import_summary.json
  results/lastfm1k_2008_monthly.csv
  results/lastfm1k_2008_march_by_plays.csv
  results/too_early_march_2008.json

Output (tracked): reports/lastfm1k-2008.v1.json

The output holds only counts, rates and model summaries: no listener IDs, no
timestamps, no artist names. It is byte-for-byte reproducible (no build time is
stored; inputs are identified by sha256). Every number is cross-checked; the
script exits non-zero if the inputs disagree with each other.

Usage: python3.12 scripts/build_reports.py [--results results] [--out reports/lastfm1k-2008.v1.json]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from pathlib import Path

SCHEMA_VERSION = 1
STOP_ORDER = [("100%", "all", "All available calls"), ("75%", "top75", "Top 75%"),
              ("50%", "top50", "Top 50%"), ("25%", "top25", "Top 25%")]


def wilson(k: int, n: int, z: float = 1.959963984540054) -> list[float] | None:
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(100 * (c - h), 1), round(100 * (c + h), 1)]


def pct(k: int, n: int) -> float | None:
    return None if n == 0 else round(100 * k / n, 1)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise SystemExit(f"error: consistency check failed: {msg}")


def build(results: Path) -> dict:
    paths = {
        "import_summary": results / "lastfm1k_2008_import_summary.json",
        "monthly": results / "lastfm1k_2008_monthly.csv",
        "march_by_plays": results / "lastfm1k_2008_march_by_plays.csv",
        "too_early": results / "too_early_march_2008.json",
    }
    missing = [str(p) for p in paths.values() if not p.is_file()]
    if missing:
        raise SystemExit("error: missing inputs (run the backtest commands in README first): " + ", ".join(missing))

    imp = json.loads(paths["import_summary"].read_text())
    exp = json.loads(paths["too_early"].read_text())
    with paths["monthly"].open() as f:
        monthly_rows = list(csv.DictReader(f))
    with paths["march_by_plays"].open() as f:
        by_plays_rows = list(csv.DictReader(f))

    # ---- full-cohort monthly curve ----
    monthly = []
    for r in monthly_rows:
        calls, correct = int(r["calls_made"]), int(r["correct_calls"])
        monthly.append({
            "month": r["month"], "eligible": int(r["eligible_listeners"]), "calls": calls,
            "correct": correct, "abstentions": int(r["abstentions"]),
            "accuracy_pct": pct(correct, calls), "accuracy_ci95": wilson(correct, calls),
        })
    check(len(monthly) == 12, "monthly results must have 12 rows")
    march = monthly[2]
    base = exp["baseline_reproduced"]
    check((march["eligible"], march["calls"], march["correct"]) ==
          (base["eligible_listeners"], base["calls_made"], base["correct_calls"]),
          "March monthly row must match the experiment's reproduced baseline")
    check(monthly[11]["correct"] == monthly[11]["calls"] == monthly[11]["eligible"], "December should be 100% by construction")
    year_end_ties = base["year_end_ties_excluded"]
    check(imp["listeners_with_plays"] - year_end_ties == march["eligible"], "listeners minus year-end ties must equal eligible")

    # ---- March by plays through March (full cohort) ----
    by_plays = []
    for r in by_plays_rows:
        calls, correct, elig = int(r["calls_made"]), int(r["correct_calls"]), int(r["eligible_listeners"])
        by_plays.append({"plays_through_march": r["plays_through_month"], "eligible": elig, "calls": calls,
                         "correct": correct, "no_plays": int(r["abstain_no_plays"]), "tied": int(r["abstain_tie"]),
                         "accuracy_pct": pct(correct, calls), "coverage_pct": pct(calls, elig)})
    check(by_plays[-1]["calls"] == march["calls"] and by_plays[-1]["correct"] == march["correct"], "breakdown totals must match March")

    # ---- held-out stops (gap rule, matched top-k) ----
    test_rows = [r for r in exp["rows"] if r["split"] == "test"]
    stops = []
    for target, key, label in STOP_ORDER:
        method = "baseline (all calls)" if target == "100%" else "gap"
        r = next(x for x in test_rows if x["keep_target"] == target and x["method"] == method)
        stayed, called = r["correct_calls"], r["calls_made"]
        s = {
            "key": key, "label": label, "keep_target": target,
            "eligible": r["eligible_listeners"], "available_calls": r["available_calls"],
            "calls": called, "correct": stayed,
            "groups": {"stayed": stayed, "lost": called - stayed, "waited": r["withheld_low_score"],
                       "tied": r["abstain_tied"], "no_plays": r["abstain_no_plays"]},
            "accuracy_pct": pct(stayed, called), "coverage_pct": pct(called, r["eligible_listeners"]),
            "accuracy_ci95": wilson(stayed, called),
            "smallest_lead_share": r["score_cutoff"],
        }
        check(sum(s["groups"].values()) == s["eligible"], f"{key}: five groups must sum to eligible listeners")
        check(s["calls"] + s["groups"]["waited"] == s["available_calls"], f"{key}: calls + waited must equal available calls")
        check(s["accuracy_pct"] == r["accuracy_pct"] and s["coverage_pct"] == r["coverage_pct"], f"{key}: rates must match source")
        stops.append(s)
    check(len({(s["groups"]["tied"], s["groups"]["no_plays"]) for s in stops}) == 1, "ties and no-play counts must be constant")
    check(stops[0]["eligible"] == exp["split"]["test"]["listeners"], "held-out eligible must match split")

    comparison = []
    for r in exp["rows"]:
        comparison.append({k: r[k] for k in ("split", "method", "keep_target", "calls_made", "correct_calls",
                                              "accuracy_pct", "coverage_pct", "withheld_low_score")})

    return {
        "schema_version": SCHEMA_VERSION,
        "dataset": {"name": "Last.fm 1K", "year": 2008, "timezone": "UTC",
                    "source": "https://zenodo.org/records/6090214", "license": "non-commercial use (Last.fm)"},
        "inputs_sha256": {name: sha256(p) for name, p in paths.items()},
        "cohort": {
            "plays_2008": imp["rows_written"], "listeners_with_plays": imp["listeners_with_plays"],
            "listeners_q1_and_q4": imp["listeners_with_plays_in_q1_and_q4"],
            "year_end_ties_excluded": year_end_ties, "eligible": march["eligible"],
            "mbid_share_pct": imp["share_rows_with_mbid_pct"],
        },
        "headline": {"month": "2008-03", "calls": march["calls"], "correct": march["correct"],
                     "eligible": march["eligible"], "accuracy_pct": march["accuracy_pct"],
                     "accuracy_ci95": march["accuracy_ci95"]},
        "monthly": monthly,
        "march_by_plays": by_plays,
        "held_out": {
            "seed": exp["seed"], "test_fraction": exp["test_fraction"],
            "train": exp["split"]["train"], "test": exp["split"]["test"],
            "stops": stops,
        },
        "model_comparison": {
            "features": exp["model"]["features"],
            "standardised_coefficients": exp["model"]["standardised_coefficients"],
            "l2": exp["l2"], "test_auc": exp["test_auc"], "train_auc": exp["train_auc"],
            "bootstrap_logreg_minus_gap": exp["bootstrap_logreg_minus_gap_test"],
            "rows": comparison,
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", type=Path, default=Path("results"))
    ap.add_argument("--out", type=Path, default=Path("reports/lastfm1k-2008.v1.json"))
    args = ap.parse_args(argv)
    report = build(args.results)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=False) + "\n")
    s = report["held_out"]["stops"]
    print(f"wrote {args.out}")
    print(f"  headline: {report['headline']['correct']}/{report['headline']['calls']} ({report['headline']['accuracy_pct']}%)")
    for x in s:
        g = x["groups"]
        print(f"  {x['label']:<20} {x['correct']}/{x['calls']} correct, {x['calls']}/{x['eligible']} called | "
              f"stayed {g['stayed']} lost {g['lost']} waited {g['waited']} tied {g['tied']} none {g['no_plays']} | "
              f"smallest lead {x['smallest_lead_share']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
