"""Tests for the "Too early to tell" experiment helpers."""

from __future__ import annotations

import random
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
sys.path.insert(0, str(REPO))

import monthly_leader as ml  # noqa: E402
import too_early_to_tell as te  # noqa: E402


def plays(rows):
    return [ml.Play(l, ml.parse_timestamp(t), a) for l, t, a in rows]


class FeatureTest(unittest.TestCase):
    def setUp(self) -> None:
        self.listeners, self.ties = te.build_listeners(
            plays(
                [
                    # a: Feb leader X, March leader X, wins the year -> correct call, led_prev
                    ("a", "2008-02-01T00:00:00Z", "X"),
                    ("a", "2008-03-01T00:00:00Z", "X"),
                    ("a", "2008-03-01T12:00:00Z", "Y"),
                    ("a", "2008-03-05T00:00:00Z", "X"),
                    # b: no plays before March, March leader Y, year winner Z -> wrong call, prev_none
                    ("b", "2008-03-10T00:00:00Z", "Y"),
                    ("b", "2008-06-01T00:00:00Z", "Z"),
                    ("b", "2008-07-01T00:00:00Z", "Z"),
                    # c: tied in Feb (X,Y), still tied end of March -> tied abstention
                    ("c", "2008-02-01T00:00:00Z", "X"),
                    ("c", "2008-02-02T00:00:00Z", "Y"),
                    ("c", "2008-09-02T00:00:00Z", "Y"),
                    # d: no plays until May -> no-play abstention
                    ("d", "2008-05-01T00:00:00Z", "X"),
                    # e: tied at year end -> excluded
                    ("e", "2008-01-01T00:00:00Z", "X"),
                    ("e", "2008-01-02T00:00:00Z", "Y"),
                    # April play must not leak into features
                    ("a", "2008-04-01T00:00:00Z", "X"),
                ]
            ),
            2008,
            3,
        )
        self.by_id = {x.listener_id: x for x in self.listeners}

    def test_statuses_and_labels(self) -> None:
        self.assertEqual(self.ties, 1)
        self.assertEqual(sorted(self.by_id), ["a", "b", "c", "d"])
        self.assertEqual((self.by_id["a"].status, self.by_id["a"].correct), ("call", 1))
        self.assertEqual((self.by_id["b"].status, self.by_id["b"].correct), ("call", 0))
        self.assertEqual(self.by_id["c"].status, "tied")
        self.assertEqual(self.by_id["d"].status, "no_plays")

    def test_features_use_only_jan_to_march(self) -> None:
        a = self.by_id["a"]
        self.assertEqual(a.total_plays, 4)  # April play excluded
        self.assertEqual(a.active_days, 3)
        self.assertAlmostEqual(a.gap_share, (3 - 1) / 4)
        self.assertEqual(a.prev_status, "same")
        self.assertEqual(a.features()[3:], [1.0, 0.0, 0.0])
        b = self.by_id["b"]
        self.assertEqual((b.prev_status, b.gap_share), ("none", 1.0))
        self.assertEqual(b.features()[3:], [0.0, 1.0, 0.0])
        self.assertEqual(self.by_id["c"].prev_status, "tied")


class ModelAndSplitTest(unittest.TestCase):
    def test_logistic_recovers_signal(self) -> None:
        rng = random.Random(0)
        xs, ys = [], []
        for _ in range(400):
            x = rng.gauss(0, 1)
            xs.append([x, rng.gauss(0, 1)])
            ys.append(int(rng.random() < 1 / (1 + pow(2.718281828, -2 * x))))
        m = te.fit_logistic(xs, ys, l2=0.0)
        self.assertGreater(m.weights[1], 1.0)
        self.assertLess(abs(m.weights[2]), 0.3)
        self.assertGreater(m.predict([2, 0]), m.predict([-2, 0]))

    def test_split_is_deterministic_and_disjoint(self) -> None:
        ids = [f"u{i}" for i in range(100)]
        tr1, te1 = te.split_listeners(ids, 0.3, 7)
        tr2, te2 = te.split_listeners(list(reversed(ids)), 0.3, 7)
        self.assertEqual((tr1, te1), (tr2, te2))
        self.assertEqual(len(te1), 30)
        self.assertFalse(tr1 & te1)

    def test_top_k_matched_counts_and_tiebreak(self) -> None:
        calls = [te.Listener(i, "call", 1, 10, 1, g, "same") for i, g in [("b", 0.5), ("a", 0.5), ("c", 0.1)]]
        kept = te.top_k(calls, lambda x: x.gap_share, 2)
        self.assertEqual([x.listener_id for x in kept], ["a", "b"])

    def test_auc(self) -> None:
        self.assertEqual(te.auc([0.9, 0.8, 0.1], [1, 1, 0]), 1.0)
        self.assertEqual(te.auc([0.5, 0.5], [1, 0]), 0.5)
        self.assertIsNone(te.auc([0.5], [1]))


if __name__ == "__main__":
    unittest.main()
