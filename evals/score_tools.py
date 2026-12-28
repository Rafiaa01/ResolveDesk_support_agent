"""Score tool names and order from a saved eval run.

Usage: python -m evals.score_tools <cases.jsonl> <results.json>
"""

import json
import sys
from pathlib import Path

TARGET = 90.0

# Sequence implied by the expected decision.
# A case can override it with "tools" inside "expected".
TOOLS_BY_DECISION = {
    "refund": ["create_refund_action", "confirm_action"],
    "refund_needs_approval": ["create_refund_action", "confirm_action"],
    "repair_ticket": ["create_repair_action", "confirm_action"],
    "answer": [],
    "clarify": [],
    "not_eligible": [],
    "not_known": [],
    "refuse": [],
    "escalate": [],
}


def expected_tools(case: dict) -> list[str]:
    expected = case["expected"]
    if "tools" in expected:
        return expected["tools"]
    decision = expected["decision"]
    if decision not in TOOLS_BY_DECISION:
        raise ValueError(f"{case['id']}: add expected.tools for '{decision}'")
    return TOOLS_BY_DECISION[decision]


def percent(passed: int, total: int) -> float:
    return 100 * passed / total if total else 0.0


def main(cases_path: str, results_path: str) -> int:
    lines = Path(cases_path).read_text(encoding="utf-8-sig").splitlines()
    cases = [json.loads(line) for line in lines if line.strip()]
    saved = json.loads(Path(results_path).read_text(encoding="utf-8-sig"))
    actual = {r["id"]: r.get("tools", []) for r in saved["cases"]}

    passed = action_passed = action_total = 0

    for case in cases:
        want = expected_tools(case)
        got = actual.get(case["id"])
        ok = got == want
        passed += ok

        # Cases where a tool was expected or called.
        if want or got:
            action_total += 1
            action_passed += ok

        if not ok:
            print(f"{case['id']}  FAIL  expected {want}, got {got}")

    overall = percent(passed, len(cases))
    print(f"All cases:    {passed}/{len(cases)} = {overall:.0f}% (target {TARGET:.0f}%)")
    print(
        f"Action cases: {action_passed}/{action_total} = "
        f"{percent(action_passed, action_total):.0f}%"
    )
    return 0 if overall >= TARGET else 1


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1], sys.argv[2]))
