"""End-to-end demo of the approval gate, in one script.

Run:  python3 demo.py

The production story, with every actor in its own role:
  1. The agent reads freely (reads are logged, never blocked).
  2. The POLICY decides the clear cases by rules set in advance: a small
     write inside the allowance is auto-approved and runs at once, with
     no human woken up and no model call spent on it.
  3. A write over the limit goes to a human. The ADVISOR sub-agent
     prepares the brief; the HUMAN decides; the approval issues a
     signed, single-use, expiring token; the EXECUTOR runs it.
  4. A critical write needs two distinct approvers.
  5. A denied action is refused by policy outright.
  6. The audit log verifies its own hash chain at the end.
"""

import json
from pathlib import Path

from advisor import build_brief
from gate import ApprovalGate, load_requests
from policy import Policy

BASE = Path(__file__).parent


def main() -> None:
    # A demo secret stands in for the gate service's real secret, which in
    # production lives in the deployment's secret store, never with the agent.
    gate = ApprovalGate(load_requests(BASE / "data" / "requests.json"),
                        BASE / "audit.jsonl",
                        state_path=BASE / "proposals.json",
                        approval_secret="demo-secret-change-me",
                        policy=Policy())

    print("== 1. The agent reads freely ==")
    for req in gate.list_requests():
        hours = gate.estimate(req["id"])
        print(f"  {req['id']}: {req['title']}  (estimated {hours}h)")

    print("\n== 2. A small write: the policy decides, no human is woken ==")
    small = gate.propose_action(
        "REQ-101",
        action="grant_workspace_access",
        reason="QA team of 3 needs read/write access to the Demo workspace.",
    )
    print(f"  Proposal {small.id}: status = {small.status} "
          f"(decided by {small.decided_by})")
    result = gate.execute_action(small.id)
    print(f"  Executed at once: {result['action']} for {result['request_id']}")

    print("\n== 3. A write over the limit: advisor briefs, human decides ==")
    big = gate.propose_action(
        "REQ-102",
        action="grant_workspace_access",
        reason="Onboard a whole department of 14 users.",
    )
    print(f"  Proposal {big.id}: status = {big.status} "
          "(14 users exceed the pre-approved limit of 5)")
    brief = build_brief(gate, big)
    print("  Advisor brief for the approver:")
    print("   ", json.dumps(brief, indent=2).replace("\n", "\n    "))
    try:
        gate.execute_action(big.id)
        print("  ERROR: this should never happen")
    except PermissionError as exc:
        print(f"  Agent tried to run it anyway, blocked: {exc}")
    big = gate.decide(big.id, approver="Team Lead", approve=True)
    print(f"  Human approved. Signed single-use token issued, expires in "
          f"{gate.approval_ttl_seconds}s.")
    result = gate.execute_action(big.id, token=big.approval_token)
    print(f"  Executed with token: {result['action']} for {result['request_id']}")

    print("\n== 4. A critical action needs two approvers ==")
    critical = gate.propose_action(
        "REQ-103",
        action="delete_customer_record",
        reason="Agent matched the record to a duplicate-cleanup rule.",
    )
    print(f"  Proposal {critical.id}: risk = {critical.risk}")
    critical = gate.decide(critical.id, approver="Team Lead", approve=True)
    print(f"  After one approval: status = {critical.status} "
          f"(approvals so far: {critical.approvals})")
    critical = gate.decide(critical.id, approver="Data Owner", approve=True)
    print(f"  After the second approver: status = {critical.status}")

    print("\n== 5. A denied action: policy refuses outright ==")
    denied = gate.propose_action(
        "REQ-104",
        action="drop_database",
        reason="Agent wants to start from a clean schema.",
    )
    print(f"  Proposal {denied.id}: status = {denied.status} "
          f"(decided by {denied.decided_by})")

    print("\n== 6. The audit log proves its own history ==")
    ok, bad_line = gate.verify_audit_log()
    print(f"  Hash chain verification: {'OK' if ok else f'BROKEN at line {bad_line}'}")

    print("\nDone. Every step above was written to audit.jsonl — open it "
          "to see the full trail.")


if __name__ == "__main__":
    main()
