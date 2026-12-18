"""Tests for the Last.fm 1K importer and the per-month breakdown."""

from __future__ import annotations

import csv
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import import_lastfm1k as lf  # noqa: E402
import month_breakdown as mb  # noqa: E402

MB1 = "15676fc4-ba0b-4871-ac8d-ef058895b075"
TSV = "\n".join(
    [
        f"user_000001\t2008-03-01T10:00:00Z\t{MB1}\tThe Dogs D'Amour\t\tHow Do You Fall",
        "user_000001\t2008-03-02T10:00:00Z\t\t  Deep   Dish \t\tTrack \"quoted\"",
        "user_000002\t2007-12-31T23:59:59Z\t\tOld Year\t\tx",            # outside year
        "user_000002\t2008-12-31T23:59:59Z\t\t   \t\tx",                    # no artist
        "user_000003\t2008-13-01\t\tBad TS\t\tx",                           # bad timestamp
        "user_000004\t2008-01-01T00:00:00Z\tonly-four-fields",              # wrong field count
        f"user_000005\t2008-10-05T08:00:00Z\tNOT-A-UUID\tSome Band\t\tx",
    ]
) + "\n"


class LastfmImporterTest(unittest.TestCase):
    def test_convert(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "in.tsv", Path(tmp) / "out.csv"
            src.write_text(TSV, encoding="utf-8")
            summary = lf.convert(src, 2008, out)
            with out.open() as handle:
                rows = list(csv.DictReader(handle))
        self.assertEqual(
            rows,
            [
                {"listener_id": "user_000001", "played_at": "2008-03-01T10:00:00Z", "artist": f"mb:{MB1}"},
                {"listener_id": "user_000001", "played_at": "2008-03-02T10:00:00Z", "artist": "name:deep dish"},
                {"listener_id": "user_000005", "played_at": "2008-10-05T08:00:00Z", "artist": "name:some band"},
            ],
        )
        self.assertEqual(
            summary["rows_skipped"],
            {"skipped_no_artist": 1, "bad_timestamp": 1, "wrong_field_count": 1},
        )
        self.assertEqual(summary["rows_outside_year"], 1)
        self.assertEqual(summary["artist_key_derivation"], {"mbid": 1, "name_fallback": 1, "name_fallback_bad_mbid": 1})
        self.assertEqual(summary["listeners_with_plays_in_q1_and_q4"], 0)
        self.assertEqual(summary["listeners_with_plays"], 2)


class BreakdownTest(unittest.TestCase):
    def test_demo_march_matches_baseline(self) -> None:
        demo = REPO / "data" / "synthetic" / "synthetic_listens_2025.csv"
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "b.csv"
            with redirect_stdout(io.StringIO()):
                code = mb.main([str(demo), "--year", "2025", "--month", "3", "--output", str(out)])
            with out.open() as handle:
                rows = {r["plays_through_month"]: r for r in csv.DictReader(handle)}
        self.assertEqual(code, 0)
        self.assertEqual(rows["all eligible"]["calls_made"], "2")
        self.assertEqual(rows["all eligible"]["accuracy_pct"], "50.0")
        self.assertEqual(rows["all eligible"]["coverage_pct"], "100.0")
        # both demo listeners have 3 plays through March
        self.assertEqual(rows["1-9"]["eligible_listeners"], "2")
        self.assertEqual(rows["0"]["coverage_pct"], "")

    def test_buckets(self) -> None:
        self.assertEqual([mb.bucket_of(n) for n in (0, 1, 9, 10, 999, 1000, 10000)],
                         ["0", "1-9", "1-9", "10-99", "100-999", "1,000-9,999", "10,000+"])


if __name__ == "__main__":
    unittest.main()
