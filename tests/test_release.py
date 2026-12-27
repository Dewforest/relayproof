"""Standard-library tests. The queue integration activates after npm ci."""

import copy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from relayproof.audit import ROOT, audit, read_recording, score, validate
from relayproof.cases import ISSUES
from relayproof.check import run_check
from relayproof.meko import Session
from relayproof.policy import POLICY, decide
from relayproof.probes import encode, reduce_failure
from relayproof.queue import Queue


class PolicyTests(unittest.TestCase):
    def test_rule7_truth_table(self):
        for smoke, replay, expected in [
            (True, True, "stage"), (True, False, "hold"), (True, None, "review"),
            (False, True, "hold"), (False, False, "hold"), (False, None, "hold"),
        ]:
            with self.subTest(smoke=smoke, replay=replay):
                receipt = None if replay is None else dict(passed=replay, expected=[[""]], actual=[[]])
                self.assertEqual(decide({"passed": smoke}, receipt, POLICY)[0], expected)

    def test_unknown_policy_cannot_stage(self):
        self.assertEqual(decide({"passed": True}, {"passed": True}, "old policy")[0], "review")

    def test_csv_preserves_exact_rows(self):
        self.assertEqual(encode([["Lake, Mia"], [""]]), '"Lake, Mia"\n""\n')
        self.assertEqual(encode([['8" frame'], ["north\nsouth"]]), '"8"" frame"\n"north\nsouth"\n')

    def test_bad_model_probe_gets_falsified(self):
        result = reduce_failure("compact", "comma")
        self.assertTrue(result["runs"][0]["passed"])
        self.assertEqual(result["kind"], "empty")
        self.assertEqual(result["minimal"]["csv"], '""\n')
        self.assertTrue(result["control"]["passed"])

    def test_support_cannot_save_an_invented_failure(self):
        with self.assertRaisesRegex(ValueError, "No probe reproduced"):
            reduce_failure("standard", "comma")


class TraceTests(unittest.TestCase):
    def setUp(self):
        self.d = read_recording()

    def test_recorded_evidence_reconciles(self):
        validate(self.d)
        self.assertEqual(len(self.d["queue"]), 14)
        self.assertEqual(len(self.d["sessions"]), 62)

    def test_report_from_trace(self):
        self.assertEqual(audit(self.d).strip(), (ROOT / "evidence" / "audit.md").read_text().strip())
        source = (ROOT / "evidence" / "scores.js").read_text().strip()
        self.assertEqual(json.loads(source.split("=",1)[1][:-1]), score(self.d))

    def test_no_private_meko_identifiers(self):
        serialized = json.dumps(self.d)
        for k in ("conversation_id", "user_id", "datapack_id", "content_base64", "embedding"):
            self.assertNotIn(k, serialized)

    def test_first_probe_is_selected_by_model(self):
        for issue in ISSUES:
            turn = self.d["sessions"][f"Report {issue.service}"]["turns"][0]
            first = self.d["artifacts"][turn["metadata"]["evidence"]]["proof"]["runs"][0]
            from relayproof.cases import EXAMPLES
            self.assertEqual(first["expected"][1], EXAMPLES[turn["metadata"]["model"]["choice"]])

    def test_tampered_evidence_rejected(self):
        artifact = next(iter(self.d["artifacts"].values()))
        artifact["fake"] = True
        with self.assertRaisesRegex(ValueError, "Artifact bytes"):
            validate(self.d)

    def test_unavailable_raw_artifact_rejected_at_retrieval(self):
        class BrokenSession:
            def call(self, *args, **kwargs):
                return {"content_base64": "e30="}
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            Session.read(BrokenSession(), "0" * 64)

    def test_memory_revision_cannot_disappear(self):
        memo = next(m for m in self.d["memories"] if m["session"] == "Report Atlas")
        memo["events"].pop()
        with self.assertRaisesRegex(ValueError, "Memory history"):
            validate(self.d)

    def test_evidence_lookup_count_comes_from_meko(self):
        row = next(c for c in self.d["calls"] if c["tool"] == "context_search")
        row["memory_n"] += 1
        with self.assertRaisesRegex(ValueError, "Search result count"):
            validate(self.d)

    def test_hidden_failure_is_exposed(self):
        row = score(self.d)[0]
        self.assertEqual((row["smoke"], row["cold"], row["shared"]), ("stage","review","hold"))

    def test_retired_history_is_excluded(self):
        gate = self.d["sessions"]["Gate shared Kite-210"]["turns"][0]
        self.assertEqual(gate["output"], "review")
        self.assertIsNone(self.d["artifacts"][gate["metadata"]["intent"]["proof"]]["evidence"])

    def test_duplicate_database_action_rejected(self):
        self.d["queue"].append(self.d["queue"][0])
        with self.assertRaisesRegex(ValueError, "Queue reconciliation"):
            validate(self.d)

    def test_recovery_requires_actual_trace_readback(self):
        get_call = next(c for c in self.d["calls"] if c["tool"] == "conversation_get")
        get_call["tool"] = "memory_search"
        with self.assertRaisesRegex(ValueError, "Missing recovery"):
            validate(self.d)

    def test_check_cli(self):
        for service, mode, expected in [("Atlas", "standard", 0), ("Atlas", "split", 2),
                                        ("Kite", "standard", 3)]:
            result = subprocess.run([sys.executable, "-B", "-m", "relayproof", "check", service,
                                     "--", sys.executable, "-B", "relayproof/importer.py", mode],
                                    cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, expected, result.stderr)
            self.assertEqual(json.loads(result.stdout)["service"], service)

    def test_check_rejects_malformed_json_shape(self):
        with self.assertRaisesRegex(ValueError, "array of arrays"):
            run_check(self.d, "Atlas", [sys.executable, "-c", "print('[12]')"])

    def test_ambiguous_reports_require_review(self):
        witness = next(x for x in self.d["artifacts"].values() if x.get("service") == "Atlas")
        self.d["artifacts"]["different"] = copy.deepcopy(witness)
        actual = run_check(self.d, "Atlas", [sys.executable, str(ROOT / "relayproof/importer.py"), "standard"])
        self.assertEqual(actual["action"], "review")


@unittest.skipUnless((ROOT / "node_modules/@electric-sql/pglite").is_dir(), "Run npm ci for PGlite")
class DatabaseTests(unittest.TestCase):
    def test_durable_retry_and_conflict(self):
        with TemporaryDirectory() as directory:
            db = Queue(Path(directory))
            intent = dict(build="Atlas-999", action="hold", proof="a" * 64)
            try:
                self.assertIsNone(db.send(intent=intent, interrupt=True))
                db.start()
                self.assertFalse(db.send(intent=intent)["inserted"])
                with self.assertRaisesRegex(ValueError, "different evidence"):
                    db.send(intent=dict(intent, action="stage"))
                with self.assertRaisesRegex(ValueError, "different evidence"):
                    db.send(intent=dict(intent, proof="b" * 64))
                self.assertEqual(db.send(audit=True), [intent])
            finally:
                db.close()
