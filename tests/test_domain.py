from unittest import TestCase

from app.domain.contracts import DEMOS, POLICY, RECORDS, SLATE
from app.domain.engine import Pick, best_slate, evaluate
from app.domain.segments import Segment
from app.domain.workflow import apply


PUBLISHER = {"actor": "tutor-wei", "role": "publisher", "generation": 1}
VIEWER = {"actor": "learner-mei", "role": "viewer", "generation": 1}
FLAG = {"segment_id": "RV-310", "segment_revision": 1, "citation": "Handout page 3 has a corrected selection"}


def merge(original, changes):
    rows = {row["id"]: row for row in original}
    rows.update({row["id"]: row for row in changes})
    return list(rows.values())


class ReplaySlateTests(TestCase):
    def test_examples_follow_expected_first_clip(self):
        for query, expected in DEMOS:
            with self.subTest(query=query):
                result = evaluate(query, RECORDS, POLICY, VIEWER)
                self.assertEqual(next((row["id"] for row in result["items"]), None), expected)

    def test_budget_can_choose_two_lower_scored_segments(self):
        segments = [Segment.parse(row, POLICY) for row in (RECORDS[0], RECORDS[2], RECORDS[4])]
        picks = [Pick(segment, score, frozenset({"pivot"})) for segment, score in zip(segments, (20, 15, 14))]
        self.assertEqual([pick.segment.key for pick in best_slate(picks, 140, 5, POLICY)], ["RV-327", "RV-346"])

    def test_same_video_overlap_prevents_duplicate_coverage_even_with_relaxed_topic_limit(self):
        outcome = evaluate(SLATE, RECORDS, {**POLICY, "topic_max": 2}, VIEWER)
        keys = {row["id"] for row in outcome["items"]}
        self.assertFalse({"RV-310", "RV-312"} <= keys)
        self.assertNotIn("RV-341", keys)
        self.assertLessEqual(outcome["used_seconds"], SLATE["budget_seconds"])

    def test_adjusted_correction_rebuilds_slate_without_stale_video(self):
        result = apply("flag_correction", FLAG, RECORDS, POLICY, PUBLISHER)
        rows = merge(RECORDS, result["changes"])
        self.assertEqual(evaluate(SLATE, rows, POLICY, VIEWER)["items"][0]["id"], "RV-312")
        patch = {**FLAG, "segment_revision": 2, "video": "W11R", "start": 20, "end": 124,
                 "keywords": ["pivot", "filter", "selection"], "day": 29}
        new = apply("publish_recut", patch, rows, POLICY, PUBLISHER)
        response = evaluate(SLATE, merge(rows, new["changes"]), POLICY, VIEWER)
        self.assertEqual(response["items"][0]["video"], "W11R")
        self.assertEqual(response["items"][0]["revision"], 3)
        self.assertEqual(response["items"][0]["corrections"], FLAG["citation"])

    def test_publishing_old_asset_again_requires_a_recut(self):
        old = apply("flag_correction", FLAG, RECORDS, POLICY, PUBLISHER)
        with self.assertRaisesRegex(ValueError, "corrected video"):
            apply("publish_recut", {**FLAG, "segment_revision": 2, "video": "W11"},
                  merge(RECORDS, old["changes"]), POLICY, PUBLISHER)

    def test_watched_progress_is_owned_and_versioned(self):
        change = apply("record_viewing", {**FLAG, "percent": 93}, RECORDS, POLICY, VIEWER)
        rows = merge(RECORDS, change["changes"])
        self.assertEqual(evaluate(SLATE, rows, POLICY, VIEWER)["items"][0]["id"], "RV-312")
        self.assertEqual(evaluate(SLATE, rows, POLICY, {**VIEWER, "actor": "other"})["items"][0]["id"], "RV-310")
        update = {**RECORDS[0], "revision": 2}
        self.assertEqual(evaluate(SLATE, merge(rows, [update]), POLICY, VIEWER)["items"][0]["id"], "RV-310")

    def test_regressing_progress_does_not_reintroduce_clip(self):
        change = apply("record_viewing", {**FLAG, "percent": 97}, RECORDS, POLICY, VIEWER)
        again = apply("record_viewing", {**FLAG, "percent": 79}, merge(RECORDS, change["changes"]), POLICY, VIEWER)
        self.assertEqual(again["response"], {"percent": 97, "updated": False})

    def test_malformed_temporal_row_quarantines_without_losing_slate(self):
        rows = merge(RECORDS, [{**RECORDS[0], "end": 12}])
        outcome = evaluate(SLATE, rows, POLICY, VIEWER)
        self.assertEqual(outcome["quarantined"], 1)
        self.assertEqual(outcome["items"][0]["id"], "RV-312")

    def test_query_rejects_bad_prerequisites_instead_of_unlocking_courses(self):
        for modules in ("dashboards", ["spreadsheets-unknown"], [False]):
            with self.subTest(modules=modules), self.assertRaises(ValueError):
                evaluate({**SLATE, "completed_modules": modules}, RECORDS, POLICY, VIEWER)
