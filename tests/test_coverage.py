from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from app import policies, releases
from app.access import Actor
from app.domain.contracts import POLICY
from app.errors import BusinessError
from app.inventory import ingest
from tests.support import CatalogCase, EDITOR, VIEWER, nonempty_example

QUERY = {"text": "rotation", "budget_seconds": 360, "completed_modules": ["sheets-basics"], "day": 30}


def clip(key, topic, quality, keywords, duration=170, day=26, requires=None, **extra):
    return {"id": key, "kind": "segment", "title": f"Rotation drill {key}", "keywords": keywords,
            "video": f"V-{key}", "start": 0, "end": duration, "topic": topic,
            "requires": ["sheets-basics"] if requires is None else requires,
            "revision": 1, "day": day, "state": "approved", "quality": quality, **extra}


def scenario_rows():
    # Four short clips on distinct topics. Rotation's clip is the first one
    # seeded, so with no rotating topic limit the four all fit in a 360 s slate.
    return [clip(f"SHORT-{index}", topic, 1, ["rotation"], duration=60) for index, topic in
            enumerate(("rotation", "audit", "import", "dashboard"))]


def preexisting_rows():
    return [clip(f"PRE-{index}", "rotation", 10, ["rotation"], duration=340) for index in range(4)]


def late_rows():
    return [clip(f"LATE-{index}", "rotation", 10, ["rotation"], duration=340) for index in range(12)]


class CoverageTests(CatalogCase):
    def publish_scenario(self, rows, policy=None):
        with self.catalog.store.transaction(write=True) as db:
            revision = policies.stage(db, policy or POLICY, "coverage")["revision"]
            ingest(db, [{"id": row["id"], "sequence": 1, "record": row} for row in rows])
            return releases.publish(db, revision, 0, "coverage")

    def test_report_matches_live_query_for_the_same_generation(self):
        generation = self.seed()
        query, expected = nonempty_example()
        report = self.catalog.coverage(EDITOR, {"requests": [{"query": query}]})
        live = self.catalog.search(VIEWER, query)
        entry = report["requests"][0]
        self.assertEqual(entry["generation"], generation)
        self.assertEqual(entry["generation"], live["generation"])
        self.assertEqual(entry["snapshot"], live["snapshot"])
        self.assertEqual(entry["covered"], live["coverage"])
        self.assertEqual(entry["slate"][0]["id"], expected)
        self.assertEqual(report["snapshot"], live["snapshot"])

    def test_two_missing_calibers_partition_the_missing_topics(self):
        self.seed()
        report = self.catalog.coverage(EDITOR, {"requests": [{"query": {**QUERY, "day": 30}}]})
        for entry in report["requests"]:
            self.assertEqual(set(entry["missing_unscheduled"]) | set(entry["missing_no_candidates"]),
                             set(entry["missing"]))
            self.assertEqual(set(entry["missing_unscheduled"]) & set(entry["missing_no_candidates"]),
                             set())
            self.assertEqual(set(entry["covered"]) | set(entry["missing"]), set(report["topics"]))
        for row in report["summary"]["topics_report"]:
            self.assertEqual(row["queries_covered"] + row["queries_missing"], report["summary"]["queries"])
            self.assertEqual(row["queries_missing_unscheduled"] + row["queries_missing_no_candidates"],
                             row["queries_missing"])

    def test_twelve_same_topic_long_clips_collapse_coverage_without_new_topics(self):
        policy = {**POLICY, "topic_max": 2, "candidate_cap": 8}
        first = self.publish_scenario(scenario_rows() + preexisting_rows(), policy)
        before = self.catalog.coverage(EDITOR, {"requests": [{"query": QUERY}]})
        self.assertEqual(before["topics"], ["audit", "dashboard", "import", "rotation"])
        self.assertEqual(sorted(before["requests"][0]["covered"]),
                         ["audit", "dashboard", "import", "rotation"])
        topics = set(before["topics"])
        self.edit("ingest", {"events": [{"id": row["id"], "sequence": 1, "record": row}
                                       for row in late_rows()]}, "late-batch")
        published = self.edit("publish", {"revision": 1, "expected_generation": first["generation"]},
                              "late-publish")
        after = self.catalog.coverage(EDITOR, {"requests": [{"query": QUERY}]})
        self.assertEqual(after["topics"], before["topics"])           # no new difficulties
        self.assertEqual(after["generation"], published["generation"])
        self.assertEqual(after["requests"][0]["covered"], ["rotation"])  # four topics -> one
        self.assertEqual(after["requests"][0]["missing"], ["audit", "dashboard", "import"])
        self.assertEqual(after["requests"][0]["missing_unscheduled"],
                         ["audit", "dashboard", "import"])
        self.assertFalse(topics - set(after["topics"]))

    def test_no_schedulable_clip_is_reported_in_the_stricter_caliber(self):
        rows = scenario_rows() + [
            clip("HIDDEN", "hidden", 9, ["rotation"], requires=["hidden-module"]),
            {**clip("HELD", "held", 9, ["rotation"]), "state": "needs_recut"},
            clip("FUTURE", "future", 9, ["rotation"], day=45),
        ]
        self.publish_scenario(rows)
        report = self.catalog.coverage(EDITOR, {"requests": [{"query": QUERY}]})
        self.assertIn("hidden", report["topics"])
        self.assertIn("held", report["topics"])
        self.assertIn("future", report["topics"])   # published, but released beyond the catalog day
        missing = report["requests"][0]["missing_no_candidates"]
        self.assertIn("hidden", missing)
        self.assertIn("held", missing)
        self.assertIn("future", missing)
        for row in report["summary"]["topics_report"]:
            if row["topic"] in {"hidden", "held", "future"}:
                self.assertFalse(row["schedulable"])

    def test_issued_report_is_pinned_while_late_records_wait_in_the_draft(self):
        self.seed()
        first = self.edit("ingest", {"events": [{"id": "NEW-1", "sequence": 1,
                              "record": clip("NEW-1", "rotation", 8, ["rotation"])}]}, "late-arrival")
        self.assertEqual(first["accepted"], ["NEW-1"])
        query = {**QUERY, "text": "newtopic rotation"}
        before = self.catalog.coverage(EDITOR, {"requests": [{"query": {**QUERY, "text": "rotation"}}]})
        self.assertNotIn("rotation", before["topics"])
        record = {"id": "NEWTOPIC", "sequence": 1,
                  "record": clip("NEWTOPIC", "newtopic", 8, ["newtopic"])}
        self.edit("ingest", {"events": [record]}, "late-newtopic")
        again = self.catalog.coverage(EDITOR, {"requests": [{"query": {**QUERY, "text": "rotation"}}]})
        self.assertEqual(again["topics"], before["topics"])          # published generation unchanged
        self.assertEqual(again["snapshot"], before["snapshot"])
        self.assertEqual(again["requests"], before["requests"])
        generation = self.catalog.status()["generation"]
        self.edit("publish", {"revision": 1, "expected_generation": generation}, "late-publish")
        next_batch = self.catalog.coverage(EDITOR, {"requests": [{"query": {"text": "newtopic",
                                                                          "budget_seconds": 360,
                                                                          "completed_modules": ["sheets-basics"],
                                                                          "day": 30}}]})
        self.assertIn("newtopic", next_batch["topics"])
        self.assertIn("newtopic", next_batch["requests"][0]["covered"])

    def test_resending_old_sequence_leaves_one_copy_and_one_report_entry(self):
        self.seed()
        batch = [{"id": "RESEND-1", "sequence": 7, "record": clip("RESEND-1", "rotation", 8, ["rotation"])}]
        first = self.edit("ingest", {"events": batch}, "batch-seven")
        self.assertEqual(first["accepted"], ["RESEND-1"])
        replay = self.edit("ingest", {"events": [{"id": "RESEND-1", "sequence": 4, "record": batch[0]["record"]}]},
                           "batch-four")
        self.assertEqual(replay["stale"], ["RESEND-1"])
        with self.catalog.store.transaction() as db:
            rows = db.execute("SELECT COUNT(*) FROM documents WHERE id='RESEND-1'").fetchone()[0]
            changes = db.execute("SELECT COUNT(*) FROM changes WHERE document_id='RESEND-1'").fetchone()[0]
        self.assertEqual((rows, changes), (1, 1))
        report = self.catalog.coverage(EDITOR, {"requests": [{"query": {**QUERY, "text": "resend"}}]})
        self.assertEqual(report["summary"]["queries"], 1)

    def test_two_shifts_submitting_the_same_batch_keep_one_copy(self):
        rows = [clip("SHIFT-1", "rotation", 8, ["rotation"])]
        self.publish_scenario(rows)
        batch = [{"id": "SHIFT-2", "sequence": 1, "record": clip("SHIFT-2", "rotation", 8, ["rotation"])}]
        gate = Barrier(2)

        def relay(actor):
            gate.wait(timeout=5)
            return self.catalog.edit(actor, "ingest", {"events": batch}, f"shift-{actor.name}")

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(relay, (Actor("day-shift", "editor"), Actor("night-shift", "editor")))
                            )
        # Both shifts accepted the batch as a duplicate; storage keeps one copy.
        self.assertEqual(sorted(result["duplicates"] for result in outcomes), [[], ["SHIFT-2"]])
        self.assertEqual(sorted(result["accepted"] for result in outcomes), [[], ["SHIFT-2"]])
        with self.catalog.store.transaction() as db:
            rows = db.execute("SELECT COUNT(*) FROM documents WHERE id='SHIFT-2'").fetchone()[0]
            changes = db.execute("SELECT COUNT(*) FROM changes WHERE document_id='SHIFT-2'").fetchone()[0]
        self.assertEqual((rows, changes), (1, 1))
        # The duplicate batch was not published, so the report stays on generation 1.
        self.assertEqual(self.catalog.status()["generation"], 1)
        report = self.catalog.coverage(EDITOR, {"requests": [{"query": {**QUERY, "text": "rotation"}}]})
        self.assertEqual(report["topics"], ["rotation"])
        self.assertEqual(len(report["requests"]), 1)

    def test_rejects_malformed_batches(self):
        self.seed()
        for body in ({}, {"requests": []}, {"requests": [{"q": {}}]}, {"requests": [{"query": []}]},
                     {"requests": [{"query": QUERY}, {"query": {**QUERY, "budget_seconds": True}}]}):
            with self.subTest(body=body), self.assertRaises(BusinessError):
                self.catalog.coverage(EDITOR, body)
        with self.assertRaises(BusinessError):
            self.catalog.coverage(VIEWER, {"requests": [{"query": QUERY}]})
