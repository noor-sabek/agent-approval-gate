"""End-to-end demo of the approval gate, in one script.

Run:  python3 demo.py

It walks through the whole story:
  1. The agent reads requests freely (reads are logged, never blocked).
  2. The agent proposes a WRITE action -> it becomes a pending proposal.
  3. The agent tries to execute immediately -> the gate refuses.
  4. A human approves the proposal.
  5. The agent executes -> success, and everything is in the audit log.
"""

from pathlib import Path

from gate import ApprovalGate, load_requests

BASE = Path(__file__).parent


def main() -> None:
    gate = ApprovalGate(load_requests(BASE / "data" / "requests.json"),
                        BASE / "audit.jsonl",
                        state_path=BASE / "proposals.json")

    print("== 1. Agent reads freely ==")
    for req in gate.list_requests():
        hours = gate.estimate(req["id"])
        print(f"  {req['id']}: {req['title']}  (estimated {hours}h)")

    print("\n== 2. Agent proposes a WRITE action ==")
    proposal = gate.propose_action(
        "REQ-101",
        action="grant_workspace_access",
        reason="QA team of 3 needs read/write access to the Demo workspace.",
    )
    print(f"  Proposal {proposal.id}: status = {proposal.status}")

    print("\n== 3. Agent tries to execute without approval ==")
    try:
        gate.execute_action(proposal.id)
        print("  ERROR: this should never happen")
    except PermissionError as exc:
        print(f"  Blocked by the gate: {exc}")

    print("\n== 4. A human approves ==")
    gate.decide(proposal.id, approver="Team Lead", approve=True)
    print(f"  Proposal {proposal.id}: status = approved")

    print("\n== 5. Agent executes, now with approval ==")
    result = gate.execute_action(proposal.id)
    print(f"  Executed: {result['action']} for {result['request_id']}")

    print("\nDone. Every step above was written to audit.jsonl — open it "
          "to see the full trail.")


if __name__ == "__main__":
    main()
