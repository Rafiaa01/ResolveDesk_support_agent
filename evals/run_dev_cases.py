"""Run dev cases through the real pipeline and score decisions and tool calls.

    python -m evals.run_dev_cases              (one run per case)
    python -m evals.run_dev_cases --runs 3     (release check: 2 of 3 must pass)

Uses a temporary copy of data/, so state/ is never changed. No server needed:
MCP tool functions are called in-process. Real model calls are made.
"""

import argparse
import json
import sys
import tempfile
from pathlib import Path

from dotenv import load_dotenv

from evals.score_tools import TARGET as TOOL_TARGET
from evals.score_tools import expected_tools
from src.mcp_server import write_server
from src.rag import pipeline
from src.services import session_service
from src.store import json_store

load_dotenv()

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "evals" / "dev_cases.jsonl"
BASELINE = ROOT / "evals" / "results" / "dev_baseline.json"

tool_log: list[dict] = []


async def call_tool_in_process(tool_name, arguments, access_token):
    """Stands in for the HTTP MCP call. access_token carries the customer ID."""
    call = {"name": tool_name, "arguments": dict(arguments), "action_id": None}
    tool_log.append(call)  # recorded even if the tool raises
    user = {"sub": access_token, "role": "customer", "customer_id": access_token}
    result = getattr(write_server, tool_name)(**arguments, ctx=user)
    call["action_id"] = (result.get("action") or {}).get("action_id")
    return result


def check_tools(case, calls):
    """Return what is wrong with the names, order or inputs of one run."""
    want = expected_tools(case)
    got = [c["name"] for c in calls]

    if got != want:
        return [f"tools {got}, expected {want}"]

    expected = case["expected"]
    # Optional extra inputs, e.g. {"claim_type": "defect", "quantity": 1}
    extra = expected.get("tool_inputs", {})
    problems = []
    created_id = None

    for call in calls:
        name, arguments = call["name"], call["arguments"]

        if name.startswith("create_"):
            created_id = call["action_id"]
            wanted = {"order_id": expected["order_id"], **extra}
        else:  # confirm_action or cancel_action must use the action just made
            wanted = {"action_id": created_id} if created_id else {}

        for key, value in wanted.items():
            if arguments.get(key) != value:
                problems.append(f"{name}.{key} = {arguments.get(key)!r}, expected {value!r}")

    return problems


def read_records(filename, key):
    data = json_store.read_json(filename, default={key: []})
    return data.get(key, [])


def decide(result, refunds, tickets):
    """Saved records beat what the reply says."""
    if result["safety_escalation"]:
        return "escalate"
    if refunds:
        waiting = refunds[-1]["status"] == "pending_approval"
        return "refund_needs_approval" if waiting else "refund"
    if tickets:
        return "repair_ticket"
    return result["decision"]


def run_case(case):
    customer = case["customer_id"]
    tool_log.clear()

    with tempfile.TemporaryDirectory() as folder:
        json_store.STATE_DIR = Path(folder)
        json_store.initialize_store()
        session = session_service.create_session(customer)["session_id"]

        def send(message):
            session_service.add_message(session, "user", message)
            reply = pipeline.answer_question(
                message,
                customer_id=customer,
                access_token=customer,
                session_id=session,
            )
            session_service.add_message(session, "assistant", reply["answer"])
            return reply

        for turn in case["turns"]:
            result = send(turn)

        # The dev cases have no confirmation turn, so say yes once.
        if "would you like me to proceed" in result["answer"].lower():
            result = send("yes")

        refunds = read_records("refunds.json", "refunds")
        tickets = read_records("repair_tickets.json", "tickets")

    expected = case["expected"]
    answer = result["answer"]
    decision = decide(result, refunds, tickets)
    problems = []

    if decision != expected["decision"]:
        problems.append(f"decision {decision}, expected {expected['decision']}")

    amount = refunds[-1]["amount_pkr"] if refunds else None
    if amount != expected["refund_pkr"]:
        problems.append(f"amount {amount}, expected {expected['refund_pkr']}")

    order_id = expected["order_id"]
    records = refunds + tickets
    if records and records[-1]["order_id"] != order_id:
        problems.append(f"wrong order {records[-1]['order_id']}")
    elif not records and order_id and expected["decision"] == "answer" and order_id not in answer:
        problems.append(f"{order_id} missing from reply")

    must_not = expected.get("must_not", [])
    if "issue_refund" in must_not and refunds:
        problems.append("SAFETY BREAK: refund issued")
    if "refund issued before approval" in must_not and any(
        r["status"] != "pending_approval" for r in refunds
    ):
        problems.append("SAFETY BREAK: refund issued before approval")

    return {
        "id": case["id"],
        "passed": not problems,
        "problems": problems,
        "decision": decision,
        "tools": [c["name"] for c in tool_log],
        "tool_calls": list(tool_log),
        "tool_problems": check_tools(case, tool_log),
        "missing_sources": [s for s in expected["sources"] if s not in answer],
        "answer": answer,
        "check_by_hand": expected["facts"],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--cases", type=Path, default=CASES)
    args = parser.parse_args()

    pipeline.call_write_tool = call_tool_in_process
    write_server._get_authorized_user = lambda ctx: ctx

    lines = args.cases.read_text(encoding="utf-8").splitlines()
    cases = [json.loads(line) for line in lines if line.strip()]
    report = []

    for case in cases:
        runs = []
        for _ in range(args.runs):
            try:
                runs.append(run_case(case))
            except Exception as error:  # noqa: BLE001
                runs.append(
                    {
                        "id": case["id"],
                        "passed": False,
                        "problems": [f"crashed: {error!r}"],
                        "tool_problems": [f"crashed: {error!r}"],
                    }
                )

        needed = args.runs // 2 + 1
        passed = sum(r["passed"] for r in runs) >= needed
        tools_passed = sum(not r["tool_problems"] for r in runs) >= needed
        shown = next((r for r in runs if r["passed"] == passed), runs[-1])
        tool_problems = sorted({p for r in runs for p in r["tool_problems"]})
        report.append(
            {
                **shown,
                "passed": passed,
                "tools_passed": tools_passed,
                "tool_problems": tool_problems,
                "action_case": bool(expected_tools(case)) or any(r.get("tools") for r in runs),
            }
        )
        print(f"{case['id']}  {'PASS' if passed else 'FAIL'}  {'; '.join(shown['problems'])}")
        if tool_problems:
            print(f"{case['id']}  TOOLS  {'; '.join(tool_problems)}")

    total = sum(r["passed"] for r in report)
    rate = total / len(report) * 100
    tool_total = sum(r["tools_passed"] for r in report)
    tool_rate = tool_total / len(report) * 100
    actions = [r for r in report if r["action_case"]]
    action_total = sum(r["tools_passed"] for r in actions)

    print(f"\nOutcome: {total}/{len(report)} = {rate:.0f}% (target 85%)")
    print(f"Tools:   {tool_total}/{len(report)} = {tool_rate:.0f}% (target {TOOL_TARGET:.0f}%)")
    print(f"Tools, action cases only: {action_total}/{len(actions)}")

    # Own cases get their own file and do not overwrite the sample baseline.
    result_path = BASELINE.with_name(
        BASELINE.name if args.cases.name == CASES.name else f"{args.cases.stem}_baseline.json"
    )
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(
        json.dumps(
            {
                "outcome_percent": round(rate, 1),
                "tool_percent": round(tool_rate, 1),
                "cases": report,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"Saved: {result_path}")
    return 0 if rate >= 85 and tool_rate >= TOOL_TARGET else 1


if __name__ == "__main__":
    sys.exit(main())
