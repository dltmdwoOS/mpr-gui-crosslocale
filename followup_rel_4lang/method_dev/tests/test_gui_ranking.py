import unittest
import numpy as np

from followup_rel_4lang.method_dev.heldout_followup.gui_ranking import (
    Ranking,
    best,
    ranks,
    rerank,
    relative,
    choose,
    edit,
    coverage_cut,
    rescue,
    relative_rewrite,
)
from followup_rel_4lang.method_dev.heldout_followup.ranking_cross import offers


class RankingTests(unittest.TestCase):
    def test_scores(self):
        self.assertEqual(best(["x", "y"], [0.7, 0.7]).confidence, 0)
        self.assertEqual(relative(["x", "y"], [1.0, 1.0]).confidence, 0)
        self.assertAlmostEqual(relative(["x", "y"], [0.94, 0.92]).confidence, 0.25)
        self.assertEqual(best(["x"], [0]).winner, "x")
        self.assertEqual(coverage_cut([1, 1, 0.2, 0.3], 3), 0.3)
        self.assertGreater(coverage_cut([1, 1], 0), 1)
        np.testing.assert_equal(ranks([0.2, 0.5, 0.5]), [3, 1.5, 1.5])
        with self.assertRaises(ValueError):
            best(["x"], [np.nan])

    def test_top_five_and_penalty(self):
        labels = list("abcdef")
        anchors = np.tile([1.0, 0.0], (4, 1))
        candidates = np.array([[1.0, 0.0], [0.0, 1.0], [0.9, 0.1], [0.9, 0.1], [0.9, 0.1], [-1.0, 0.0]])
        scores = np.array([0.8, 0.75, 0.7, 0.6, 0.5, 0.4])
        diff, ratio = rerank(labels, scores, candidates, anchors)
        self.assertEqual((diff.winner, ratio.winner), ("b", "b"))
        row = dict(question_stem="a", inventory={x: x for x in labels})
        vectors = dict(zip(labels, np.eye(6)))
        vectors["q"] = scores
        row["question_stem"] = "q"
        group = offers({"id": row}, {"id": {(0, 1): Ranking("a", 0.05)}}, vectors)
        self.assertEqual(group["id", (0, 1)][2], labels[:5])

    def test_safety(self):
        row = dict(question_stem="Foo 1", options=dict.fromkeys("ABCD", ""))
        self.assertEqual(choose("Foo", ["Foo"], {"Foo": "Foo"}, None), {})
        self.assertEqual(choose("Foo Foo", ["Foo"], {"bar": "Bar"}, None), {})
        base = {(0, 3): Ranking("Bar", 0.2), (0, 5): Ranking("Bar 1", 0.05)}
        self.assertEqual(edit(row, rescue(base, base, 0.01), 0.1)[0], "Bar 1")
        self.assertEqual(edit(row, {(0, 5): Ranking("Bar 2", 1.0)}, 0.1)[1], {})
        v = {"Foo": np.array([1.0, 0.0]), "x": np.array([0.94, 0.34]), "y": np.array([0.92, 0.39])}
        self.assertEqual(relative_rewrite(row, ["Foo"], {"x": "x", "y": "y"}, v, 0.23)[0], "x 1")
        self.assertEqual(relative_rewrite(row, ["Foo"], {"x": "x", "y": "y"}, v, 0.26)[0], "Foo 1")


if __name__ == "__main__":
    unittest.main()
