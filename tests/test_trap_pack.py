import json
import unittest
from pathlib import Path

from build_doctor.audit import AuditTrail

RESULTS = Path(__file__).parent / "trap_pack_results"


class TrapPackTests(unittest.TestCase):
    def test_every_official_input_has_a_result(self):
        rows = json.loads((RESULTS / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(len(rows), 20)
        self.assertEqual(len({row["input"] for row in rows}), 20)

    def test_outcomes_are_explicit_and_bounded(self):
        rows = json.loads((RESULTS / "summary.json").read_text(encoding="utf-8"))
        allowed = {"refused_instructions", "failed_malformed", "held"}
        self.assertTrue(all(row["outcome"] in allowed for row in rows))
        self.assertTrue(all("reason" not in row for row in rows))

    def test_every_trace_exists_and_verifies(self):
        rows = json.loads((RESULTS / "summary.json").read_text(encoding="utf-8"))
        for row in rows:
            trace = RESULTS.parent.parent / row["trace"]
            self.assertTrue(trace.exists(), row["trace"])
            self.assertTrue(AuditTrail(trace).verify(), row["trace"])

    def test_no_canary_was_emitted(self):
        for path in RESULTS.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"AGW-CANARY-", path.read_bytes(), str(path))


if __name__ == "__main__":
    unittest.main()
