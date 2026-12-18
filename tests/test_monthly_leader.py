"""Tests for the monthly-leader baseline. Run: python3 -m unittest -v"""

from __future__ import annotations

import csv
import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import monthly_leader as ml

REPO = Path(__file__).resolve().parent.parent
DEMO_INPUT = REPO / "data" / "synthetic" / "synthetic_listens_2025.csv"


def run_cli(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = ml.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def write_csv(directory: Path, rows: list[tuple[str, str, str]], name: str = "in.csv") -> Path:
    path = directory / name
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["listener_id", "played_at", "artist"])
        writer.writerows(rows)
    return path


def read_rows(path: Path) -> dict[str, dict[str, str]]:
    with path.open(newline="") as handle:
        return {row["month"]: row for row in csv.DictReader(handle)}


class DemoDatasetTest(unittest.TestCase):
    """End-to-end checks on the committed synthetic 2025 demo input."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.output = Path(cls.tmp.name) / "out" / "monthly_2025.csv"
        cls.code, cls.stdout, cls.stderr = run_cli(
            str(DEMO_INPUT), "--year", "2025", "--output", str(cls.output)
        )
        cls.rows = read_rows(cls.output)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_exit_code_and_header(self) -> None:
        self.assertEqual(self.code, 0, self.stderr)
        with self.output.open() as handle:
            self.assertEqual(handle.readline().strip(), ",".join(ml.OUTPUT_COLUMNS))
        self.assertEqual(len(self.rows), 12)

    def test_march_one_of_two_correct(self) -> None:
        r = self.rows["2025-03"]
        self.assertEqual(
            (r["eligible_listeners"], r["calls_made"], r["correct_calls"], r["abstentions"], r["accuracy_pct"]),
            ("2", "2", "1", "0", "50.0"),
        )

    def test_december_two_of_two_correct(self) -> None:
        r = self.rows["2025-12"]
        self.assertEqual(
            (r["eligible_listeners"], r["calls_made"], r["correct_calls"], r["abstentions"], r["accuracy_pct"]),
            ("2", "2", "2", "0", "100.0"),
        )

    def test_january_zero_calls_blank_accuracy(self) -> None:
        r = self.rows["2025-01"]
        self.assertEqual((r["calls_made"], r["abstentions"], r["accuracy_pct"]), ("0", "2", ""))

    def test_february_tie_abstains(self) -> None:
        # listener_01 is 1-1 between two artists; listener_02 leads with Basalt (wrong).
        r = self.rows["2025-02"]
        self.assertEqual(
            (r["calls_made"], r["correct_calls"], r["abstentions"], r["accuracy_pct"]),
            ("1", "0", "1", "0.0"),
        )

    def test_summary_printed(self) -> None:
        self.assertIn("excluded (tied for #1 at year-end): 0", self.stdout)
        self.assertIn("2025-03", self.stdout)


class ScoringRulesTest(unittest.TestCase):
    def plays(self, rows: list[tuple[str, str, str]]) -> list[ml.Play]:
        return [ml.Play(l, ml.parse_timestamp(t), a) for l, t, a in rows]

    def test_year_end_tie_listener_excluded(self) -> None:
        report = ml.evaluate(
            self.plays(
                [
                    ("tied", "2025-01-05T00:00:00Z", "X"),
                    ("tied", "2025-06-05T00:00:00Z", "Y"),
                    ("clear", "2025-01-05T00:00:00Z", "X"),
                ]
            ),
            2025,
        )
        self.assertEqual(report.excluded_year_end_tie, 1)
        self.assertEqual(report.listeners_with_plays, 2)
        jan = report.months[0]
        self.assertEqual((jan.eligible_listeners, jan.calls_made, jan.correct_calls), (1, 1, 1))

    def test_all_listeners_excluded_gives_zero_calls(self) -> None:
        report = ml.evaluate(
            self.plays([("t", "2025-01-01T00:00:00Z", "X"), ("t", "2025-01-02T00:00:00Z", "Y")]), 2025
        )
        self.assertEqual(report.excluded_year_end_tie, 1)
        for m in report.months:
            self.assertEqual((m.eligible_listeners, m.calls_made, m.abstentions), (0, 0, 0))
            self.assertIsNone(m.accuracy_pct)

    def test_monthly_tie_abstains_then_resolves(self) -> None:
        report = ml.evaluate(
            self.plays(
                [
                    ("l", "2025-01-10T00:00:00Z", "X"),
                    ("l", "2025-01-11T00:00:00Z", "Y"),
                    ("l", "2025-02-11T00:00:00Z", "X"),
                ]
            ),
            2025,
        )
        jan, feb = report.months[0], report.months[1]
        self.assertEqual((jan.calls_made, jan.tied_leaders, jan.no_plays_yet), (0, 1, 0))
        self.assertIsNone(jan.accuracy_pct)
        self.assertEqual((feb.calls_made, feb.correct_calls), (1, 1))

    def test_utc_boundaries(self) -> None:
        # 2025-01-01T03:00+05:00 is 2024-12-31 22:00 UTC -> outside 2025.
        # 2026-01-01T00:30+01:00 is 2025-12-31 23:30 UTC -> December 2025.
        report = ml.evaluate(
            self.plays(
                [
                    ("l", "2025-01-01T03:00:00+05:00", "X"),
                    ("l", "2026-01-01T00:30:00+01:00", "Y"),
                ]
            ),
            2025,
        )
        self.assertEqual((report.plays_in_year, report.plays_outside_year), (1, 1))
        self.assertEqual(report.months[10].no_plays_yet, 1)  # November: nothing yet
        self.assertEqual(report.months[11].correct_calls, 1)  # December: Y


class TimestampParsingTest(unittest.TestCase):
    def test_accepted_formats(self) -> None:
        cases = {
            "2025-03-14T09:30:00Z": "2025-03-14T09:30:00+00:00",
            "2025-03-14T09:30:00+02:00": "2025-03-14T07:30:00+00:00",
            "2025-03-14 09:30:00": "2025-03-14T09:30:00+00:00",
            "2025-03-14T09:30Z": "2025-03-14T09:30:00+00:00",
            "2025-03-14T09:30:00.5-05:00": "2025-03-14T14:30:00.500000+00:00",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(ml.parse_timestamp(raw).isoformat(), expected)

    def test_rejected_formats(self) -> None:
        for raw in ["2025-03-14", "03/14/2025 09:30", "1741944600", "2025-13-01T00:00:00Z", "20250314T093000Z"]:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                ml.parse_timestamp(raw)


class InvalidInputTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.out = self.dir / "out.csv"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_bad_timestamp_reports_line(self) -> None:
        path = write_csv(self.dir, [("l", "2025-01-01T00:00:00Z", "X"), ("l", "yesterday", "X")])
        code, _, err = run_cli(str(path), "--year", "2025", "--output", str(self.out))
        self.assertEqual(code, 2)
        self.assertIn("line 3", err)
        self.assertIn("'yesterday'", err)
        self.assertFalse(self.out.exists())

    def test_missing_column(self) -> None:
        path = self.dir / "bad.csv"
        path.write_text("listener_id,timestamp,artist\nl,2025-01-01T00:00:00Z,X\n")
        code, _, err = run_cli(str(path), "--year", "2025", "--output", str(self.out))
        self.assertEqual(code, 2)
        self.assertIn("missing required column(s): played_at", err)

    def test_empty_artist(self) -> None:
        path = write_csv(self.dir, [("l", "2025-01-01T00:00:00Z", "  ")])
        code, _, err = run_cli(str(path), "--year", "2025", "--output", str(self.out))
        self.assertEqual(code, 2)
        self.assertIn("line 2: empty value for artist", err)

    def test_missing_file(self) -> None:
        code, _, err = run_cli(str(self.dir / "nope.csv"), "--year", "2025", "--output", str(self.out))
        self.assertEqual(code, 2)
        self.assertIn("cannot open input file", err)


if __name__ == "__main__":
    unittest.main()
