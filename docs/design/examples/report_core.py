"""Small deterministic reporting example, not a FHIR validator or measure engine.

The caller supplies normalized findings and explicit coverage. Real adapters must
validate their inputs and retain the original OperationOutcome as audit evidence.
"""

from collections import Counter
from dataclasses import asdict, dataclass
from enum import Enum
import json
from typing import Iterable


class Coverage(str, Enum):
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"
    FAILED = "failed"
    NOT_RUN = "not-run"


class RuleStatus(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not-applicable"


SEVERITIES = ("fatal", "error", "warning", "information")


@dataclass(frozen=True)
class RuleResult:
    rule_id: str
    status: RuleStatus
    blocks_readiness: bool


def count_outcome(outcome: dict) -> dict[str, int]:
    """Count all raw issues; malformed output must not become a clean result."""
    if outcome.get("resourceType") != "OperationOutcome":
        raise ValueError("Expected an OperationOutcome")
    issues = outcome.get("issue")
    if not isinstance(issues, list) or not issues:
        raise ValueError("OperationOutcome.issue must be a nonempty list")
    counts: Counter[str] = Counter()
    for issue in issues:
        if not isinstance(issue, dict):
            raise ValueError("Each issue must be an object")
        severity = issue.get("severity")
        if not isinstance(severity, str) or severity not in SEVERITIES:
            raise ValueError("Unsupported R4 issue severity")
        if not isinstance(issue.get("code"), str) or not issue["code"]:
            raise ValueError("Each issue requires a code")
        counts[severity] += 1
    return {severity: counts[severity] for severity in SEVERITIES}


def conformance_status(
    required_coverage: dict[str, Coverage],
    outcomes: Iterable[dict],
) -> dict:
    """Aggregate known data findings independently from execution coverage.

    Only data-conformance outcomes belong here. The adapter must classify tool
    failures separately; a crash diagnostic is not proof of a bad document.
    """
    if not required_coverage:
        raise ValueError("At least one required coverage stage is necessary")
    if any(not isinstance(state, Coverage) for state in required_coverage.values()):
        raise ValueError("Coverage must use explicit Coverage states")
    total: Counter[str] = Counter()
    outcome_count = 0
    for outcome in outcomes:
        total.update(count_outcome(outcome))
        outcome_count += 1
    complete = all(state == Coverage.COMPLETE for state in required_coverage.values())
    if complete and outcome_count == 0:
        raise ValueError("Complete validation requires structured outcome evidence")
    if total["fatal"] or total["error"]:
        status = "fail"
    elif complete:
        status = "pass"
    else:
        status = "indeterminate"
    return {
        "status": status,
        "coverageComplete": complete,
        "counts": {severity: total[severity] for severity in SEVERITIES},
        "coverage": {
            stage: state.value for stage, state in sorted(required_coverage.items())
        },
    }


def readiness_status(results: Iterable[RuleResult], *, evaluated: bool) -> str:
    """Unknown is distinct from failure, and advisory rules cannot block readiness."""
    rules = list(results)
    if not evaluated:
        if rules:
            raise ValueError("Unevaluated readiness cannot contain rule results")
        return "not-evaluated"
    if not rules:
        raise ValueError("Evaluated readiness requires explicit rule results")
    if len({rule.rule_id for rule in rules}) != len(rules):
        raise ValueError("Duplicate rule IDs")
    if any(not isinstance(rule.status, RuleStatus) for rule in rules):
        raise ValueError("Rules require explicit RuleStatus values")
    blocking = [rule for rule in rules if rule.blocks_readiness]
    if any(rule.status == RuleStatus.FAIL for rule in blocking):
        return "not-ready"
    if any(rule.status == RuleStatus.UNKNOWN for rule in blocking):
        return "indeterminate"
    return "ready"


def demo_report() -> dict:
    """Synthetic report illustrating a terminology outage and unknown evidence."""
    outcome = {
        "resourceType": "OperationOutcome",
        "issue": [{
            "severity": "warning",
            "code": "business-rule",
            "diagnostics": "Synthetic warning for the reporting example",
        }],
    }
    rules = [RuleResult("DEMO-IDENTITY-01", RuleStatus.UNKNOWN, True)]
    return {
        "exampleOnly": True,
        "rulePack": "demo-readiness/0.1.0",
        "conformance": conformance_status(
            {"profiles": Coverage.COMPLETE, "terminology": Coverage.INCOMPLETE},
            [outcome],
        ),
        "readiness": readiness_status(rules, evaluated=True),
        "rules": [asdict(rule) for rule in rules],
        "measureCalculation": "not-evaluated",
    }


if __name__ == "__main__":
    print(json.dumps(demo_report(), indent=2, sort_keys=True))
