"""Tests for the ListenBrainz pilot importer. Skipped when pyarrow is not installed."""

from __future__ import annotations

import csv
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path

HAVE_PYARROW = importlib.util.find_spec("pyarrow") is not None
SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"

MB1 = "9854d99f-d954-4c0f-9ae5-58a0cdd885f5"
MB2 = "0383dadf-2a4e-4d10-a46a-e9e041da8eb3"


@unittest.skipUnless(HAVE_PYARROW, "pyarrow not installed")
class ImporterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        sys.path.insert(0, str(SCRIPTS))
        import import_listenbrainz  # noqa: E402

        cls.mod = import_listenbrainz

    def test_artist_key_rules(self) -> None:
        key = self.mod.artist_key
        self.assertEqual(key([MB1], "Crowded House"), (f"mb:{MB1}", "mbid_single"))
        self.assertEqual(key([MB2, MB1], "A feat. B"), (f"mb:{MB2}", "mbid_multi"))
        self.assertEqual(key(None, "  Some   Band "), ("name:some band", "name_fallback"))
        self.assertEqual(key([], "X"), ("name:x", "name_fallback"))
        self.assertEqual(key(["not-a-uuid"], "X"), ("name:x", "name_fallback_bad_mbid"))
        self.assertEqual(key(None, "   "), (None, "dropped_no_artist"))

    def test_end_to_end_sampling_and_utc(self) -> None:
        import pyarrow as pa
        import pyarrow.parquet as pq

        rows = {
            "listened_at": [
                datetime(2024, 12, 31, 23, 59, 59),  # outside 2025
                datetime(2025, 3, 31, 23, 0, 0),
                datetime(2025, 3, 31, 23, 30, 0),
                datetime(2025, 3, 31, 22, 0, 0),
                datetime(2025, 3, 31, 21, 0, 0),
            ],
            "user_id": [1, 1, 2, 3, 3],
            "artist_name": ["Old", "Crowded House", "A feat. B", "", "Unmapped Band"],
            "artist_credit_mbids": [None, [MB1], [MB2, MB1], None, None],
        }
        schema = pa.schema(
            [
                ("listened_at", pa.timestamp("ns")),
                ("user_id", pa.int64()),
                ("artist_name", pa.string()),
                ("artist_credit_mbids", pa.list_(pa.string())),
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src = tmp / "m.parquet"
            pq.write_table(pa.table(rows, schema=schema), src)
            out, summ = tmp / "out.csv", tmp / "s.json"
            argv = [str(src), "--year", "2025", "--sample-size", "3", "--output", str(out), "--summary", str(summ)]
            with redirect_stdout(io.StringIO()):
                self.assertEqual(self.mod.main(argv), 0)
            with out.open() as handle:
                written = list(csv.DictReader(handle))
            summary = json.loads(summ.read_text())

        self.assertEqual(summary["member_rows_outside_year"], 1)
        self.assertEqual(summary["candidate_listeners_in_year"], 3)
        self.assertEqual(summary["rows_dropped"], 1)
        self.assertEqual(len(written), 3)
        self.assertTrue(all(r["listener_id"].startswith("lb_") for r in written))
        self.assertNotIn("1", {r["listener_id"] for r in written})
        self.assertEqual(
            sorted(r["artist"] for r in written),
            sorted([f"mb:{MB1}", f"mb:{MB2}", "name:unmapped band"]),
        )
        self.assertIn("2025-03-31T23:00:00Z", {r["played_at"] for r in written})

        # Sampling is by listener and deterministic: sample size 1 keeps all rows of one user.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src = tmp / "m.parquet"
            pq.write_table(pa.table(rows, schema=schema), src)
            ids = []
            for _ in range(2):
                out = tmp / "o.csv"
                argv = [str(src), "--year", "2025", "--sample-size", "1", "--output", str(out), "--summary", str(tmp / "s.json")]
                with redirect_stdout(io.StringIO()):
                    self.mod.main(argv)
                with out.open() as handle:
                    ids.append({r["listener_id"] for r in csv.DictReader(handle)})
            self.assertEqual(ids[0], ids[1])
            self.assertLessEqual(len(ids[0]), 1)


if __name__ == "__main__":
    unittest.main()
