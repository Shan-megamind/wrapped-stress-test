#!/usr/bin/env python3
"""Wrapped Stress Test: monthly-leader baseline.

Question: if we pick a listener's leading artist at the end of each month,
how often does that artist finish the calendar year at #1?

Usage:
    python3 monthly_leader.py INPUT.csv --year 2025 --output results/monthly_2025.csv

Input CSV columns (header required, extra columns ignored):
    listener_id, played_at, artist
Each row is one logged play. All month/year boundaries are in UTC.

Accepted played_at formats (ISO 8601, date AND time required):
    2025-03-14T09:30:00Z
    2025-03-14T09:30:00+02:00        (offset converted to UTC)
    2025-03-14 09:30:00              (no offset: assumed to be UTC)
    2025-03-14T09:30Z / 2025-03-14T09:30:00.123456-05:00
The date/time separator may be "T" or a space; seconds and fractional
seconds are optional; the offset may be "Z" or +HH:MM / -HH:MM.

Standard library only; requires Python 3.12+.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

REQUIRED_COLUMNS = ("listener_id", "played_at", "artist")
OUTPUT_COLUMNS = (
    "month",
    "eligible_listeners",
    "calls_made",
    "correct_calls",
    "abstentions",
    "accuracy_pct",
)

_TIMESTAMP_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?(Z|[+-]\d{2}:\d{2})?$"
)


class InputError(ValueError):
    """Raised for malformed input; the message is meant for the user."""


@dataclass(frozen=True)
class Play:
    listener_id: str
    played_at: datetime  # always timezone-aware, UTC
    artist: str


@dataclass(frozen=True)
class MonthResult:
    month: str  # "YYYY-MM"
    eligible_listeners: int
    calls_made: int
    correct_calls: int
    abstentions: int
    no_plays_yet: int
    tied_leaders: int

    @property
    def accuracy_pct(self) -> float | None:
        if self.calls_made == 0:
            return None
        return 100.0 * self.correct_calls / self.calls_made


@dataclass(frozen=True)
class YearReport:
    year: int
    months: list[MonthResult]
    listeners_with_plays: int
    excluded_year_end_tie: int
    plays_in_year: int
    plays_outside_year: int


def parse_timestamp(raw: str) -> datetime:
    """Parse a documented ISO 8601 timestamp and return it in UTC."""
    text = raw.strip()
    if not _TIMESTAMP_RE.match(text):
        raise ValueError(f"unsupported timestamp format: {raw!r}")
    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:  # e.g. month 13, Feb 30
        raise ValueError(f"invalid timestamp: {raw!r} ({exc})") from None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def read_plays(path: Path) -> list[Play]:
    """Read and validate the input CSV. Raises InputError on any bad row."""
    try:
        handle = path.open(newline="", encoding="utf-8-sig")
    except OSError as exc:
        raise InputError(f"cannot open input file {path}: {exc.strerror}") from None

    plays: list[Play] = []
    with handle:
        reader = csv.DictReader(handle)
        header = [h.strip() for h in (reader.fieldnames or [])]
        missing = [c for c in REQUIRED_COLUMNS if c not in header]
        if missing:
            raise InputError(
                f"{path}: missing required column(s): {', '.join(missing)}; "
                f"expected header with {', '.join(REQUIRED_COLUMNS)}"
            )
        reader.fieldnames = header

        for row in reader:
            line = reader.line_num
            values = {c: (row.get(c) or "").strip() for c in REQUIRED_COLUMNS}
            empty = [c for c, v in values.items() if not v]
            if empty:
                raise InputError(f"{path}, line {line}: empty value for {', '.join(empty)}")
            try:
                played_at = parse_timestamp(values["played_at"])
            except ValueError as exc:
                raise InputError(
                    f"{path}, line {line}: {exc}. "
                    "Expected ISO 8601 like 2025-03-14T09:30:00Z, "
                    "2025-03-14T09:30:00+02:00 or 2025-03-14 09:30:00 (UTC assumed)."
                ) from None
            plays.append(Play(values["listener_id"], played_at, values["artist"]))
    return plays


def unique_leader(counts: Counter[str]) -> str | None:
    """Return the single top artist by play count, or None if empty or tied."""
    if not counts:
        return None
    ranked = counts.most_common(2)
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        return None
    return ranked[0][0]


def evaluate(plays: list[Play], year: int) -> YearReport:
    """Score end-of-month cumulative leaders against the full-year winner."""
    # listener -> month (1..12) -> Counter of plays in that month only
    by_listener: dict[str, dict[int, Counter[str]]] = {}
    outside = 0
    for play in plays:
        if play.played_at.year != year:
            outside += 1
            continue
        months = by_listener.setdefault(play.listener_id, {})
        months.setdefault(play.played_at.month, Counter())[play.artist] += 1

    winners: dict[str, str] = {}
    excluded = 0
    for listener, months in by_listener.items():
        total: Counter[str] = Counter()
        for c in months.values():
            total.update(c)
        winner = unique_leader(total)
        if winner is None:
            excluded += 1
        else:
            winners[listener] = winner

    eligible = len(winners)
    running = {listener: Counter() for listener in winners}
    results: list[MonthResult] = []
    for month in range(1, 13):
        calls = correct = no_plays = tied = 0
        for listener, winner in winners.items():
            running[listener].update(by_listener[listener].get(month, Counter()))
            if not running[listener]:
                no_plays += 1
                continue
            leader = unique_leader(running[listener])
            if leader is None:
                tied += 1
                continue
            calls += 1
            correct += leader == winner
        results.append(
            MonthResult(
                month=f"{year:04d}-{month:02d}",
                eligible_listeners=eligible,
                calls_made=calls,
                correct_calls=correct,
                abstentions=no_plays + tied,
                no_plays_yet=no_plays,
                tied_leaders=tied,
            )
        )

    return YearReport(
        year=year,
        months=results,
        listeners_with_plays=len(by_listener),
        excluded_year_end_tie=excluded,
        plays_in_year=len(plays) - outside,
        plays_outside_year=outside,
    )


def format_accuracy(value: float | None) -> str:
    return "" if value is None else f"{value:.1f}"


def write_results(report: YearReport, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(OUTPUT_COLUMNS)
        for m in report.months:
            writer.writerow(
                [
                    m.month,
                    m.eligible_listeners,
                    m.calls_made,
                    m.correct_calls,
                    m.abstentions,
                    format_accuracy(m.accuracy_pct),
                ]
            )


def render_summary(report: YearReport, output: Path) -> str:
    lines = [
        f"Wrapped Stress Test: monthly leader vs. {report.year} year-end #1 (UTC)",
        f"  plays in {report.year}: {report.plays_in_year}"
        f"  (skipped outside {report.year}: {report.plays_outside_year})",
        f"  listeners with plays: {report.listeners_with_plays}",
        f"  excluded (tied for #1 at year-end): {report.excluded_year_end_tie}",
        f"  scored listeners: {report.listeners_with_plays - report.excluded_year_end_tie}",
        "",
        f"  {'month':<8} {'eligible':>8} {'calls':>6} {'correct':>8} "
        f"{'abstain':>8} {'(none/tie)':>11} {'accuracy':>9}",
    ]
    for m in report.months:
        acc = m.accuracy_pct
        acc_text = "—" if acc is None else f"{acc:.1f}%"
        lines.append(
            f"  {m.month:<8} {m.eligible_listeners:>8} {m.calls_made:>6} "
            f"{m.correct_calls:>8} {m.abstentions:>8} "
            f"{f'{m.no_plays_yet}/{m.tied_leaders}':>11} {acc_text:>9}"
        )
    lines += ["", f"  results written to {output}"]
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Score each listener's end-of-month cumulative leading artist "
            "against their full-year #1 artist (UTC boundaries)."
        ),
        epilog=(
            "Timestamps: ISO 8601 with date and time, e.g. 2025-03-14T09:30:00Z, "
            "2025-03-14T09:30:00+02:00, or 2025-03-14 09:30:00 (no offset = UTC)."
        ),
    )
    parser.add_argument("input", type=Path, help="CSV with listener_id, played_at, artist")
    parser.add_argument("--year", type=int, required=True, help="calendar year to score (UTC)")
    parser.add_argument("--output", type=Path, required=True, help="path for the monthly results CSV")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not 1 <= args.year <= 9999:
        print(f"error: --year must be between 1 and 9999, got {args.year}", file=sys.stderr)
        return 2
    try:
        plays = read_plays(args.input)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    report = evaluate(plays, args.year)
    try:
        write_results(report, args.output)
    except OSError as exc:
        print(f"error: cannot write output {args.output}: {exc.strerror}", file=sys.stderr)
        return 1
    print(render_summary(report, args.output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
