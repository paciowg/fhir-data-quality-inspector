"""Boundary tests that prevent incomplete processing from being reported as a pass."""

import unittest

from report_core import (
    Coverage, RuleResult, RuleStatus, conformance_status, count_outcome,
    demo_report, readiness_status,
)


def outcome(severity="information"):
    return {
        "resourceType": "OperationOutcome",
        "issue": [{"severity": severity, "code": "informational"}],
    }


class ReportingTests(unittest.TestCase):
    def test_complete_coverage_can_pass_with_warning(self):
        result = conformance_status({"profiles": Coverage.COMPLETE}, [outcome("warning")])
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["counts"]["warning"], 1)

    def test_every_incomplete_state_prevents_pass(self):
        for state in (Coverage.INCOMPLETE, Coverage.FAILED, Coverage.NOT_RUN):
            with self.subTest(state=state):
                result = conformance_status({"terminology": state}, [outcome()])
                self.assertEqual(result["status"], "indeterminate")

    def test_known_error_remains_failure_with_incomplete_coverage(self):
        result = conformance_status({"terminology": Coverage.INCOMPLETE}, [outcome("error")])
        self.assertEqual(result["status"], "fail")
        self.assertFalse(result["coverageComplete"])

    def test_fatal_is_a_failure(self):
        result = conformance_status({"profiles": Coverage.COMPLETE}, [outcome("fatal")])
        self.assertEqual(result["status"], "fail")

    def test_empty_coverage_and_missing_evidence_are_rejected(self):
        with self.assertRaises(ValueError):
            conformance_status({}, [outcome()])
        with self.assertRaises(ValueError):
            conformance_status({"profiles": Coverage.COMPLETE}, [])

    def test_malformed_outcomes_never_become_empty_success(self):
        invalid = [
            {}, {"resourceType": "OperationOutcome", "issue": []},
            {"resourceType": "OperationOutcome", "issue": [None]},
            outcome("success"), outcome(["error"]),
            {"resourceType": "OperationOutcome", "issue": [{"severity": "error"}]},
        ]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(ValueError):
                count_outcome(value)

    def test_all_outcomes_contribute_counts(self):
        result = conformance_status(
            {"profiles": Coverage.COMPLETE}, [outcome("error"), outcome("error")]
        )
        self.assertEqual(result["counts"]["error"], 2)

    def test_unknown_and_failed_readiness_are_distinct(self):
        for status, expected in [(RuleStatus.UNKNOWN, "indeterminate"),
                                 (RuleStatus.FAIL, "not-ready"),
                                 (RuleStatus.PASS, "ready"),
                                 (RuleStatus.NOT_APPLICABLE, "ready")]:
            with self.subTest(status=status):
                self.assertEqual(readiness_status(
                    [RuleResult("rule", status, True)], evaluated=True), expected)

    def test_advisory_failure_does_not_block_readiness(self):
        self.assertEqual(readiness_status(
            [RuleResult("advisory", RuleStatus.FAIL, False)], evaluated=True), "ready")

    def test_unexecuted_rule_pack_is_not_ready(self):
        self.assertEqual(readiness_status([], evaluated=False), "not-evaluated")
        with self.assertRaises(ValueError):
            readiness_status([], evaluated=True)

    def test_duplicate_rules_and_inconsistent_execution_are_rejected(self):
        rule = RuleResult("same", RuleStatus.PASS, True)
        with self.assertRaises(ValueError):
            readiness_status([rule, rule], evaluated=True)
        with self.assertRaises(ValueError):
            readiness_status([rule], evaluated=False)

    def test_replay_has_identical_substantive_results(self):
        self.assertEqual(demo_report(), demo_report())


if __name__ == "__main__":
    unittest.main()
