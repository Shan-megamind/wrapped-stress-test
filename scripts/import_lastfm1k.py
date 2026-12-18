#!/usr/bin/env python3
"""Convert the Last.fm 1K event file to the baseline input CSV for one year.

Input: userid-timestamp-artid-artname-traid-traname.tsv (headerless, tab-separated)
    userid \t timestamp \t musicbrainz-artist-id \t artist-name \t musicbrainz-track-id \t track-name

Output columns: listener_id, played_at, artist  (the schema monthly_leader.py reads)

Rules
  * The file is split on tabs only (no CSV quoting: track names contain quotes).
  * A line must have exactly 6 fields, a non-empty userid, and a timestamp of the
    form YYYY-MM-DDTHH:MM:SSZ (UTC); otherwise it is skipped and counted.
  * Only plays whose UTC timestamp falls in --year are written.
  * listener_id = the dataset's own pseudonymous userid (user_000001 ...).
  * artist = "mb:<musicbrainz-artist-id>" when that field is a valid UUID,
    else "name:<artist-name casefolded, whitespace collapsed>".
    A row with neither is skipped and counted.
  * played_at is written unchanged as ISO 8601 UTC ("...Z").

Also writes an aggregate-only JSON summary (no listener-level data).
Standard library only.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

TS_RE = re.compile(r"^(\d{4})-(\d{2})-\d{2}T\d{2}:\d{2}:\d{2}Z$")
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def artist_key(mbid: str, name: str) -> tuple[str | None, str]:
    mbid = mbid.strip().lower()
    if UUID_RE.match(mbid):
        return f"mb:{mbid}", "mbid"
    norm = " ".join(name.split()).casefold()
    if norm:
        return f"name:{norm}", "name_fallback_bad_mbid" if mbid else "name_fallback"
    return None, "skipped_no_artist"


def convert(src: Path, year: int, out: Path) -> dict:
    lines = 0
    skipped: Counter[str] = Counter()
    derivation: Counter[str] = Counter()
    by_month: Counter[int] = Counter()
    outside_years: Counter[str] = Counter()
    listener_months: dict[str, set[int]] = defaultdict(set)
    mb_names: set[str] = set()  # normalized names seen alongside an MBID
    fallback_names: Counter[str] = Counter()
    written = 0

    out.parent.mkdir(parents=True, exist_ok=True)
    with src.open(encoding="utf-8", newline="") as fin, out.open("w", newline="", encoding="utf-8") as fout:
        writer = csv.writer(fout)
        writer.writerow(["listener_id", "played_at", "artist"])
        for line in fin:
            lines += 1
            fields = line.rstrip("\r\n").split("\t")
            if len(fields) != 6:
                skipped["wrong_field_count"] += 1
                continue
            user, ts, mbid, name = (f.strip() for f in fields[:4])
            if not user:
                skipped["empty_userid"] += 1
                continue
            m = TS_RE.match(ts)
            if not m:
                skipped["bad_timestamp"] += 1
                continue
            if int(m.group(1)) != year:
                outside_years[m.group(1)] += 1
                continue
            key, how = artist_key(mbid, name)
            if key is None:
                skipped[how] += 1
                continue
            derivation[how] += 1
            norm = " ".join(name.split()).casefold()
            if how == "mbid":
                if norm:
                    mb_names.add(norm)
            else:
                fallback_names[norm] += 1
            month = int(m.group(2))
            by_month[month] += 1
            listener_months[user].add(month)
            writer.writerow([user, ts, key])
            written += 1

    q1 = {u for u, ms in listener_months.items() if ms & {1, 2, 3}}
    q4 = {u for u, ms in listener_months.items() if ms & {10, 11, 12}}
    split_names = [n for n in fallback_names if n in mb_names]
    return {
        "source_file": src.name,
        "year": year,
        "lines_read": lines,
        "rows_written": written,
        "rows_skipped": dict(skipped),
        "rows_skipped_total": sum(skipped.values()),
        "rows_outside_year": sum(outside_years.values()),
        "rows_outside_year_by_year": dict(sorted(outside_years.items())),
        "artist_key_derivation": dict(derivation),
        "share_rows_with_mbid_pct": round(100 * derivation["mbid"] / written, 2) if written else None,
        "name_fallback_names_also_seen_with_mbid": {
            "distinct_names": len(split_names),
            "rows": sum(fallback_names[n] for n in split_names),
        },
        "plays_by_month": {f"{year}-{m:02d}": by_month[m] for m in range(1, 13)},
        "months_with_plays": sum(1 for m in range(1, 13) if by_month[m]),
        "listeners_with_plays": len(listener_months),
        "listeners_with_plays_in_q1": len(q1),
        "listeners_with_plays_in_q4": len(q4),
        "listeners_with_plays_in_q1_and_q4": len(q1 & q4),
        "listeners_by_active_month_count": dict(
            sorted(Counter(len(ms) for ms in listener_months.values()).items())
        ),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tsv", type=Path, help="userid-timestamp-artid-artname-traid-traname.tsv")
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--output", type=Path, required=True, help="baseline CSV (under data/private/)")
    ap.add_argument("--summary", type=Path, required=True, help="aggregate JSON summary")
    args = ap.parse_args(argv)
    if not args.tsv.is_file():
        print(f"error: {args.tsv} not found (download instructions in README)", file=sys.stderr)
        return 2
    try:
        summary = convert(args.tsv, args.year, args.output)
    except UnicodeDecodeError as exc:
        print(f"error: {args.tsv} is not valid UTF-8: {exc}", file=sys.stderr)
        return 2
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.summary.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
