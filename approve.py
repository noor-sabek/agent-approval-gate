"""The human approver's command line.

In a real deployment the approver is a person in a UI (a board, a chat
approval card, an admin page). Here it is a tiny CLI, on purpose: the
agent and the approver are separate actors, and this script is the
approver's side of the gate.

Usage:
    python3 approve.py list
    python3 approve.py approve prop-xxxxxxxx --by "Team Lead"
    python3 approve.py reject  prop-xxxxxxxx --by "Team Lead"
"""

from __future__ import annotations

import argparse
from pathlib import Path

from gate import ApprovalGate, load_requests

BASE = Path(__file__).parent


def make_gate() -> ApprovalGate:
    # Must match the gate service's secret so approval tokens verify.
    # Demo value; in production this comes from the secret store.
    return ApprovalGate(load_requests(BASE / "data" / "requests.json"),
                        BASE / "audit.jsonl",
                        state_path=BASE / "proposals.json",
                        approval_secret="demo-secret-change-me")


def main() -> None:
    parser = argparse.ArgumentParser(description="Human side of the approval gate")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="Show all proposals and their status")

    for verb in ("approve", "reject"):
        p = sub.add_parser(verb, help=f"{verb.capitalize()} a pending proposal")
        p.add_argument("proposal_id")
        p.add_argument("--by", default="approver", help="Approver name")

    args = parser.parse_args()
    gate = make_gate()

    if args.cmd == "list":
        if not gate.proposals:
            print("No proposals yet. Ask the agent to propose an action first.")
        for p in gate.proposals.values():
            print(f"{p.id}  [{p.status}]  request={p.request_id}  "
                  f"action={p.action!r}  decided_by={p.decided_by}")
        return

    proposal = gate.decide(args.proposal_id, args.by,
                           approve=(args.cmd == "approve"))
    print(f"Proposal {proposal.id} is now: {proposal.status} (by {args.by})")
    if proposal.status == "pending" and proposal.approvals:
        print(f"Critical action: approvals so far {proposal.approvals}; "
              "one more distinct approver is required.")
    if proposal.approval_token:
        print(f"Approval token (single-use, expires in "
              f"{gate.approval_ttl_seconds}s): {proposal.approval_token}")
        print("Hand this token to whoever executes the action.")


if __name__ == "__main__":
    main()
