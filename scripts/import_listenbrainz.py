#!/usr/bin/env python3
"""Convert one ListenBrainz Spark-dump Parquet member into the baseline input CSV.

Output columns: listener_id, played_at, artist  (the schema monthly_leader.py reads)

Pipeline
  1. Read the member and keep listens whose listened_at falls in --year (UTC).
  2. Candidate listeners = every user_id with at least one such listen.
  3. Sample BY LISTENER: rank candidates by sha256("<salt>:<user_id>") and keep
     the first --sample-size. Deterministic, independent of row order.
  4. Keep every --year listen for the sampled listeners.
  5. listener_id = "lb_" + first 12 hex chars of that same hash (pseudonym;
     the numeric user_id is never written out).
  6. artist = "mb:<first artist MBID of the credit>" when the row carries valid
     artist_credit_mbids, otherwise "name:<casefolded, space-collapsed
     artist_name>". Rows with neither are dropped and counted.
  7. played_at is written as ISO 8601 UTC with a "Z" suffix.

An aggregate-only summary (no listener-level data) is written as JSON.

Requires pyarrow (pilot-only dependency; the baseline itself is stdlib-only).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import statistics
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

try:
    import pyarrow.parquet as pq
except ImportError:  # pragma: no cover
    sys.exit("error: this importer needs pyarrow (pip install -r requirements-pilot.txt)")

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
COLUMNS = ["listened_at", "user_id", "artist_name", "artist_credit_mbids"]
DEFAULT_SALT = "wrapped-stress-test-pilot-v1"


def listener_hash(salt: str, user_id: int) -> str:
    return hashlib.sha256(f"{salt}:{user_id}".encode()).hexdigest()


def artist_key(mbids: list[str] | None, name: str | None) -> tuple[str | None, str]:
    """Return (artist key or None, how it was derived)."""
    cleaned = [m.strip().lower() for m in (mbids or []) if m and m.strip()]
    if cleaned and all(UUID_RE.match(m) for m in cleaned):
        return f"mb:{cleaned[0]}", "mbid_multi" if len(cleaned) > 1 else "mbid_single"
    norm = " ".join((name or "").split()).casefold()
    if norm:
        return f"name:{norm}", "name_fallback_bad_mbid" if cleaned else "name_fallback"
    return None, "dropped_no_artist"


def to_utc(ts: datetime) -> datetime:
    # Spark writes listened_at as a naive timestamp holding UTC wall time.
    return ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("parquet", type=Path, help="one Parquet member fetched with listenbrainz_fetch.py")
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--sample-size", type=int, default=100, help="number of listeners to keep")
    ap.add_argument("--salt", default=DEFAULT_SALT, help="hash salt for sampling and pseudonyms")
    ap.add_argument("--output", type=Path, required=True, help="baseline CSV (keep it out of git)")
    ap.add_argument("--summary", type=Path, required=True, help="aggregate JSON summary")
    args = ap.parse_args(argv)

    if not args.parquet.is_file():
        print(f"error: {args.parquet} not found; fetch it first (see README)", file=sys.stderr)
        return 2
    table = pq.read_table(args.parquet, columns=COLUMNS)
    rows = table.to_pylist()
    member_rows = len(rows)
    ts_all = [r["listened_at"] for r in rows]

    in_year = []
    for r in rows:
        when = to_utc(r["listened_at"])
        if when.year == args.year:
            in_year.append((r["user_id"], when, r["artist_credit_mbids"], r["artist_name"]))

    candidates = sorted({u for u, *_ in in_year}, key=lambda u: listener_hash(args.salt, u))
    sampled = {u: "lb_" + listener_hash(args.salt, u)[:12] for u in candidates[: args.sample_size]}

    out_rows, how = [], Counter()
    for user_id, when, mbids, name in in_year:
        if user_id not in sampled:
            continue
        key, derivation = artist_key(mbids, name)
        how[derivation] += 1
        if key is None:
            continue
        out_rows.append((sampled[user_id], when, key))
    out_rows.sort(key=lambda r: (r[0], r[1], r[2]))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as handle:
        w = csv.writer(handle)
        w.writerow(["listener_id", "played_at", "artist"])
        for lid, when, key in out_rows:
            w.writerow([lid, when.strftime("%Y-%m-%dT%H:%M:%SZ"), key])

    # ---- aggregate diagnostics only ----
    per_listener = Counter(lid for lid, _, _ in out_rows)
    times = [when for _, when, _ in out_rows]
    by_month = Counter(when.strftime("%Y-%m") for when in times)
    mb_names = {k for _, _, k in out_rows if k.startswith("mb:")}
    name_keys = {k for _, _, k in out_rows if k.startswith("name:")}
    exact_dupes = len(out_rows) - len(set(out_rows))
    sample_in_year = sum(how.values())
    summary = {
        "source_file": args.parquet.name,
        "source_sha256": hashlib.sha256(args.parquet.read_bytes()).hexdigest(),
        "member_rows": member_rows,
        "member_listened_at_min_utc": to_utc(min(ts_all)).isoformat() if ts_all else None,
        "member_listened_at_max_utc": to_utc(max(ts_all)).isoformat() if ts_all else None,
        "year": args.year,
        "member_rows_in_year": len(in_year),
        "member_rows_outside_year": member_rows - len(in_year),
        "candidate_listeners_in_year": len(candidates),
        "sample_size_requested": args.sample_size,
        "sampled_listeners": len(sampled),
        "sample_method": f"rank user_id by sha256('{args.salt}:<user_id>'), keep first {args.sample_size}",
        "sampled_rows_in_year": sample_in_year,
        "rows_written": len(out_rows),
        "rows_dropped": how["dropped_no_artist"],
        "artist_key_derivation": dict(sorted(how.items())),
        "share_rows_with_mbid_pct": round(
            100 * (how["mbid_single"] + how["mbid_multi"]) / sample_in_year, 1
        ) if sample_in_year else None,
        "distinct_artist_keys": {"mb": len(mb_names), "name": len(name_keys)},
        "exact_duplicate_rows_kept": exact_dupes,
        "coverage": {
            "played_at_min_utc": times and min(times).isoformat(),
            "played_at_max_utc": times and max(times).isoformat(),
            "distinct_utc_days": len({t.date() for t in times}),
            "months_with_plays": sorted(by_month),
            "plays_by_month": dict(sorted(by_month.items())),
        },
        "plays_per_listener": {
            "min": min(per_listener.values(), default=0),
            "median": statistics.median(per_listener.values()) if per_listener else 0,
            "max": max(per_listener.values(), default=0),
        },
    }
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.summary.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
