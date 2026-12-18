#!/usr/bin/env python3
""""Too early to tell": which March leader calls should we keep?

Starting point is monthly_leader.py's March calls (same tie, abstention and
year-end exclusion rules). Each call is labelled correct if the March leader
finished the year at #1. We then compare two label-free ways of ranking calls
so that only the most confident ones are kept:

  gap     (#1 plays - #2 plays) / all plays, Jan 1 through end of --month
  logreg  logistic regression on: gap share, log1p(total plays),
          log1p(active UTC days), and the end-of-previous-month leader status
          as explicit indicators: led_prev (same artist led), prev_none (no
          plays yet), prev_tied (tie for the lead); reference = a different
          artist led.

Every feature uses only plays from Jan 1 through the end of --month (UTC).

Protocol
  * Eligible listeners (unique year-end #1) are split BY LISTENER with
    random.Random(--seed) into train and test (--test-fraction).
  * The model is fitted on train-set calls only (standardised features,
    Newton-Raphson, L2 penalty --l2 on non-intercept weights).
  * Main comparison, on test listeners only: keep the top k calls by score,
    k = round(f * available test calls) for f in 25/50/75%, so both methods
    keep exactly the same number of calls. Ranking uses scores only; test
    labels are used only to count correct calls. Score ties break on
    listener_id.
  * Secondary check: score cut-offs chosen on the TRAIN set (the score
    reaching f of train calls) applied unchanged to test listeners.

Standard library only. Writes aggregate results only.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import monthly_leader as ml  # noqa: E402

FEATURES = ["gap_share", "log_total_plays", "log_active_days", "led_prev", "prev_none", "prev_tied"]
FRACTIONS = (0.25, 0.50, 0.75)
RESULT_COLUMNS = ["split", "method", "keep_target", "eligible_listeners", "available_calls",
                  "calls_made", "correct_calls", "accuracy_pct", "coverage_pct",
                  "abstain_no_plays", "abstain_tied", "withheld_low_score", "score_cutoff"]


@dataclass
class Listener:
    listener_id: str
    status: str  # "call", "no_plays" or "tied"
    correct: int | None  # 1/0 for calls, None otherwise
    total_plays: int
    active_days: int
    gap_share: float | None
    prev_status: str  # "same", "different", "none", "tied"

    def features(self) -> list[float]:
        return [
            self.gap_share or 0.0,
            math.log1p(self.total_plays),
            math.log1p(self.active_days),
            float(self.prev_status == "same"),
            float(self.prev_status == "none"),
            float(self.prev_status == "tied"),
        ]


def build_listeners(plays: list[ml.Play], year: int, month: int) -> tuple[list[Listener], int]:
    """Per eligible listener: March outcome and Jan..month features. Returns (listeners, year-end ties)."""
    full: dict[str, Counter[str]] = {}
    through: dict[str, Counter[str]] = {}
    prev: dict[str, Counter[str]] = {}
    days: dict[str, set] = {}
    for p in plays:
        if p.played_at.year != year:
            continue
        lid = p.listener_id
        full.setdefault(lid, Counter())[p.artist] += 1
        if p.played_at.month <= month:
            through.setdefault(lid, Counter())[p.artist] += 1
            days.setdefault(lid, set()).add(p.played_at.date())
            if p.played_at.month < month:
                prev.setdefault(lid, Counter())[p.artist] += 1

    out, ties = [], 0
    for lid in sorted(full):
        winner = ml.unique_leader(full[lid])
        if winner is None:
            ties += 1
            continue
        sofar = through.get(lid, Counter())
        total = sum(sofar.values())
        top = sofar.most_common(2)
        leader = ml.unique_leader(sofar)
        if not sofar:
            status, correct = "no_plays", None
        elif leader is None:
            status, correct = "tied", None
        else:
            status, correct = "call", int(leader == winner)
        gap = None
        if top:
            gap = (top[0][1] - (top[1][1] if len(top) > 1 else 0)) / total
        prev_counts = prev.get(lid, Counter())
        prev_leader = ml.unique_leader(prev_counts)
        if not prev_counts:
            prev_status = "none"
        elif prev_leader is None:
            prev_status = "tied"
        else:
            prev_status = "same" if prev_leader == leader else "different"
        out.append(Listener(lid, status, correct, total, len(days.get(lid, ())), gap, prev_status))
    return out, ties


# ---------- logistic regression (Newton-Raphson, L2), pure Python ----------

def _solve(a: list[list[float]], b: list[float]) -> list[float]:
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[piv] = m[piv], m[col]
        if abs(m[col][col]) < 1e-12:
            raise ValueError("singular Hessian")
        for r in range(n):
            if r != col:
                f = m[r][col] / m[col][col]
                for c in range(col, n + 1):
                    m[r][c] -= f * m[col][c]
    return [m[i][n] / m[i][i] for i in range(n)]


@dataclass
class LogisticModel:
    means: list[float]
    stds: list[float]
    weights: list[float]  # [intercept, w1..wk] on standardised features
    iterations: int

    def _z(self, x: list[float]) -> list[float]:
        return [1.0] + [(v - mu) / sd for v, mu, sd in zip(x, self.means, self.stds)]

    def predict(self, x: list[float]) -> float:
        return _sigmoid_dot(self.weights, self._z(x))


def fit_logistic(xs: list[list[float]], ys: list[int], l2: float = 1.0, max_iter: int = 50) -> LogisticModel:
    k = len(xs[0])
    means = [sum(x[j] for x in xs) / len(xs) for j in range(k)]
    stds = []
    for j in range(k):
        var = sum((x[j] - means[j]) ** 2 for x in xs) / len(xs)
        stds.append(math.sqrt(var) if var > 0 else 1.0)
    model = LogisticModel(means, stds, [0.0] * (k + 1), 0)
    zs = [model._z(x) for x in xs]
    for it in range(1, max_iter + 1):
        grad = [0.0] * (k + 1)
        hess = [[0.0] * (k + 1) for _ in range(k + 1)]
        for z, y in zip(zs, ys):
            p = _sigmoid_dot(model.weights, z)
            for i in range(k + 1):
                grad[i] += (y - p) * z[i]
                for j in range(k + 1):
                    hess[i][j] += p * (1 - p) * z[i] * z[j]
        for i in range(1, k + 1):  # L2 on weights, not intercept
            grad[i] -= l2 * model.weights[i]
            hess[i][i] += l2
        step = _solve(hess, grad)
        model.weights = [w + s for w, s in zip(model.weights, step)]
        model.iterations = it
        if max(abs(s) for s in step) < 1e-10:
            break
    return model


def _sigmoid_dot(w: list[float], z: list[float]) -> float:
    t = sum(a * b for a, b in zip(w, z))
    return 1 / (1 + math.exp(-t)) if t >= 0 else math.exp(t) / (1 + math.exp(t))


# ---------- evaluation ----------

def split_listeners(ids: list[str], test_fraction: float, seed: int) -> tuple[set[str], set[str]]:
    order = sorted(ids)
    random.Random(seed).shuffle(order)
    n_test = round(len(order) * test_fraction)
    return set(order[n_test:]), set(order[:n_test])


def auc(scores: list[float], labels: list[int]) -> float | None:
    pos = [s for s, y in zip(scores, labels) if y == 1]
    neg = [s for s, y in zip(scores, labels) if y == 0]
    if not pos or not neg:
        return None
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def pct(a: int, b: int) -> float | None:
    return None if b == 0 else round(100 * a / b, 1)


def result_row(split: str, method: str, target: str, group: list[Listener], kept: list[Listener],
               cutoff: float | None) -> dict:
    calls = [x for x in group if x.status == "call"]
    correct = sum(x.correct for x in kept)
    return {
        "split": split, "method": method, "keep_target": target,
        "eligible_listeners": len(group), "available_calls": len(calls),
        "calls_made": len(kept), "correct_calls": correct,
        "accuracy_pct": pct(correct, len(kept)), "coverage_pct": pct(len(kept), len(group)),
        "abstain_no_plays": sum(x.status == "no_plays" for x in group),
        "abstain_tied": sum(x.status == "tied" for x in group),
        "withheld_low_score": len(calls) - len(kept),
        "score_cutoff": None if cutoff is None else round(cutoff, 6),
    }


def top_k(calls: list[Listener], score, k: int) -> list[Listener]:
    return sorted(calls, key=lambda x: (-score(x), x.listener_id))[:k]


def bootstrap_accuracy_diff(calls: list[Listener], scores: dict[str, dict[str, float]],
                            fractions=FRACTIONS, n: int = 2000, seed: int = 0) -> dict[str, dict]:
    """Paired bootstrap over test listeners: logreg minus gap accuracy (points) at each keep fraction."""
    rng = random.Random(seed)
    out = {}
    draws = [[rng.choice(calls) for _ in calls] for _ in range(n)]
    for f in fractions:
        diffs = []
        for sample in draws:
            k = round(f * len(sample))
            if k == 0:
                continue
            acc = {}
            for name in ("gap", "logreg"):
                kept = sorted(sample, key=lambda x: (-scores[name][x.listener_id], x.listener_id))[:k]
                acc[name] = 100 * sum(x.correct for x in kept) / k
            diffs.append(acc["logreg"] - acc["gap"])
        diffs.sort()
        out[f"{f:.0%}"] = {
            "mean_diff_pts": round(sum(diffs) / len(diffs), 1) if diffs else None,
            "ci95_pts": [round(diffs[int(0.025 * len(diffs))], 1), round(diffs[int(0.975 * len(diffs)) - 1], 1)]
            if diffs else None,
        }
    return out


def run(plays: list[ml.Play], year: int, month: int, seed: int, test_fraction: float, l2: float) -> dict:
    listeners, ties = build_listeners(plays, year, month)

    # Reproduce the baseline month exactly.
    ref = ml.evaluate(plays, year)
    ref_m = ref.months[month - 1]
    calls_all = [x for x in listeners if x.status == "call"]
    mine = (len(listeners), len(calls_all), sum(x.correct for x in calls_all),
            sum(x.status == "no_plays" for x in listeners), sum(x.status == "tied" for x in listeners))
    theirs = (ref_m.eligible_listeners, ref_m.calls_made, ref_m.correct_calls, ref_m.no_plays_yet, ref_m.tied_leaders)
    if mine != theirs or ties != ref.excluded_year_end_tie:
        raise SystemExit(f"error: per-listener labels {mine} disagree with monthly_leader {theirs}")

    train_ids, test_ids = split_listeners([x.listener_id for x in listeners], test_fraction, seed)
    train = [x for x in listeners if x.listener_id in train_ids]
    test = [x for x in listeners if x.listener_id in test_ids]
    train_calls = [x for x in train if x.status == "call"]
    test_calls = [x for x in test if x.status == "call"]

    model = fit_logistic([x.features() for x in train_calls], [x.correct for x in train_calls], l2=l2)
    scorers = {"gap": lambda x: x.gap_share, "logreg": lambda x: model.predict(x.features())}

    # For the keep-everything row, score_cutoff is the smallest observed gap share among the calls.
    min_gap = min((x.gap_share for x in test_calls), default=None)
    rows = [result_row("test", "baseline (all calls)", "100%", test, test_calls, min_gap)]
    for f in FRACTIONS:
        k = round(f * len(test_calls))
        for name, score in scorers.items():
            kept = top_k(test_calls, score, k)
            rows.append(result_row("test", name, f"{f:.0%}", test, kept, score(kept[-1]) if kept else None))

    # Secondary: cut-offs fixed on the training set, applied to test as-is.
    rows.append(result_row("test (train cut-offs)", "baseline (all calls)", "100%", test, test_calls, min_gap))
    for f in FRACTIONS:
        k_train = round(f * len(train_calls))
        for name, score in scorers.items():
            cutoff = score(top_k(train_calls, score, k_train)[-1])
            kept = [x for x in test_calls if score(x) >= cutoff]
            rows.append(result_row("test (train cut-offs)", name, f"{f:.0%}", test, kept, cutoff))

    test_scores = {name: {x.listener_id: sc(x) for x in test_calls} for name, sc in scorers.items()}
    boot = bootstrap_accuracy_diff(test_calls, test_scores, seed=seed)

    def describe(group: list[Listener], calls: list[Listener]) -> dict:
        return {"listeners": len(group), "calls": len(calls), "correct": sum(x.correct for x in calls),
                "no_plays": sum(x.status == "no_plays" for x in group),
                "tied": sum(x.status == "tied" for x in group)}

    return {
        "year": year, "month": month, "seed": seed, "test_fraction": test_fraction, "l2": l2,
        "baseline_reproduced": {
            "eligible_listeners": mine[0], "calls_made": mine[1], "correct_calls": mine[2],
            "abstain_no_plays": mine[3], "abstain_tied": mine[4], "year_end_ties_excluded": ties,
        },
        "prev_month_status_among_calls": dict(Counter(x.prev_status for x in calls_all)),
        "split": {"train": describe(train, train_calls), "test": describe(test, test_calls)},
        "model": {
            "features": FEATURES,
            "intercept": round(model.weights[0], 6),
            "standardised_coefficients": dict(zip(FEATURES, (round(w, 6) for w in model.weights[1:]))),
            "feature_means": dict(zip(FEATURES, (round(v, 6) for v in model.means))),
            "feature_stds": dict(zip(FEATURES, (round(v, 6) for v in model.stds))),
            "newton_iterations": model.iterations,
        },
        "test_auc": {name: auc([s(x) for x in test_calls], [x.correct for x in test_calls])
                     for name, s in scorers.items()},
        "train_auc": {name: auc([s(x) for x in train_calls], [x.correct for x in train_calls])
                      for name, s in scorers.items()},
        "bootstrap_logreg_minus_gap_test": {"resamples": 2000, "seed": seed, "by_keep_target": boot},
        "rows": rows,
    }


def render(report: dict) -> str:
    b, s = report["baseline_reproduced"], report["split"]
    lines = [
        f"Too early to tell: {report['year']}-{report['month']:02d} calls (seed {report['seed']}, "
        f"test fraction {report['test_fraction']})",
        f"  baseline reproduced: {b['eligible_listeners']} eligible, {b['calls_made']} calls, "
        f"{b['correct_calls']} correct (no plays {b['abstain_no_plays']}, tied {b['abstain_tied']}; "
        f"year-end ties excluded {b['year_end_ties_excluded']})",
        f"  train: {s['train']['listeners']} listeners, {s['train']['calls']} calls | "
        f"test: {s['test']['listeners']} listeners, {s['test']['calls']} calls",
        f"  test AUC  gap {report['test_auc']['gap']:.3f}  logreg {report['test_auc']['logreg']:.3f}",
    ]
    boot = report["bootstrap_logreg_minus_gap_test"]["by_keep_target"]
    lines.append("  logreg - gap accuracy at matched k (paired bootstrap, 95% CI, points): "
                 + "; ".join(f"{k} {v['mean_diff_pts']:+.1f} [{v['ci95_pts'][0]:+.1f}, {v['ci95_pts'][1]:+.1f}]"
                             for k, v in boot.items()))
    current = None
    for r in report["rows"]:
        if r["split"] != current:
            current = r["split"]
            lines += ["", f"  [{current}]",
                      f"  {'method':<21}{'keep':>5}{'calls':>7}{'correct':>8}{'accuracy':>10}{'coverage':>10}"
                      f"{'no plays':>9}{'tied':>6}{'withheld':>9}"]
        acc = "—" if r["accuracy_pct"] is None else f"{r['accuracy_pct']:.1f}%"
        lines.append(f"  {r['method']:<21}{r['keep_target']:>5}{r['calls_made']:>7}{r['correct_calls']:>8}"
                     f"{acc:>10}{r['coverage_pct']:>9.1f}%{r['abstain_no_plays']:>9}{r['abstain_tied']:>6}"
                     f"{r['withheld_low_score']:>9}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", type=Path)
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--month", type=int, default=3, choices=range(2, 12), metavar="2-11")
    ap.add_argument("--seed", type=int, default=2008)
    ap.add_argument("--test-fraction", type=float, default=0.3)
    ap.add_argument("--l2", type=float, default=1.0)
    ap.add_argument("--output", type=Path, required=True, help="aggregate results CSV")
    ap.add_argument("--report", type=Path, required=True, help="aggregate JSON report")
    args = ap.parse_args(argv)
    try:
        plays = ml.read_plays(args.input)
    except ml.InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    report = run(plays, args.year, args.month, args.seed, args.test_fraction, args.l2)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as handle:
        w = csv.DictWriter(handle, fieldnames=RESULT_COLUMNS)
        w.writeheader()
        for r in report["rows"]:
            w.writerow({k: ("" if v is None else v) for k, v in r.items()})
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(render(report))
    print(f"\n  written: {args.output}, {args.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
