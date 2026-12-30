"""Tests for the approval gate. Run with:  python3 -m pytest -q
(Or simply: python3 tests/test_gate.py)"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from gate import ApprovalGate, ServiceRequest, estimate_effort  # noqa: E402

REQUESTS = [
    ServiceRequest("REQ-1", "Access for two users", "workspace_access",
                   "a@example.com", users=2),
    ServiceRequest("REQ-2", "New project", "new_project",
                   "b@example.com", users=10),
]


def make_gate() -> ApprovalGate:
    tmp = Path(tempfile.mkdtemp())
    return ApprovalGate(REQUESTS, tmp / "audit.jsonl", state_path=tmp / "p.json")


def test_reads_are_free():
    gate = make_gate()
    assert len(gate.list_requests()) == 2
    assert gate.get_request("REQ-1")["title"] == "Access for two users"


def test_effort_table():
    assert estimate_effort("workspace_access", 2) == 1
    assert estimate_effort("workspace_access", 5) == 2
    assert estimate_effort("new_project", 10) == 24


def test_write_is_blocked_until_approved():
    gate = make_gate()
    proposal = gate.propose_action("REQ-1", "grant_access", "needed")
    try:
        gate.execute_action(proposal.id)
        raise AssertionError("execution should have been blocked")
    except PermissionError:
        pass
    gate.decide(proposal.id, "Lead", approve=True)
    assert gate.execute_action(proposal.id)["executed"] is True


def test_rejected_proposal_never_executes():
    gate = make_gate()
    proposal = gate.propose_action("REQ-2", "create_project", "needed")
    gate.decide(proposal.id, "Lead", approve=False)
    try:
        gate.execute_action(proposal.id)
        raise AssertionError("rejected proposal must not execute")
    except PermissionError:
        pass


def test_audit_log_records_events():
    gate = make_gate()
    gate.list_requests()
    lines = gate.audit_path.read_text().strip().splitlines()
    assert lines and '"read"' in lines[0]


if __name__ == "__main__":
    for name, fn in sorted(list(globals().items())):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("All tests passed.")
