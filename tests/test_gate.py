"""Tests for the approval gate. Run with:  python3 -m pytest -q
(Or simply: python3 tests/test_gate.py)"""

import json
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


def make_secure_gate(ttl: int = 900) -> ApprovalGate:
    tmp = Path(tempfile.mkdtemp())
    return ApprovalGate(REQUESTS, tmp / "audit.jsonl", state_path=tmp / "p.json",
                        approval_secret="test-secret", approval_ttl_seconds=ttl)


def test_audit_chain_verifies_and_detects_tampering():
    gate = make_gate()
    gate.list_requests()
    gate.propose_action("REQ-1", "grant_access", "needed")
    ok, bad = gate.verify_audit_log()
    assert ok and bad is None
    lines = gate.audit_path.read_text(encoding="utf-8").splitlines()
    record = json.loads(lines[0])
    record["tool"] = "forged_tool"
    lines[0] = json.dumps(record, ensure_ascii=False)
    gate.audit_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ok, bad = gate.verify_audit_log()
    assert not ok and bad == 1


def test_token_required_and_single_use():
    gate = make_secure_gate()
    proposal = gate.propose_action("REQ-1", "grant_access", "needed")
    proposal = gate.decide(proposal.id, "Lead", approve=True)
    assert proposal.approval_token
    try:
        gate.execute_action(proposal.id)
        raise AssertionError("execution without token should fail")
    except PermissionError:
        pass
    try:
        gate.execute_action(proposal.id, token="wrong-token")
        raise AssertionError("execution with a wrong token should fail")
    except PermissionError:
        pass
    assert gate.execute_action(proposal.id, token=proposal.approval_token)["executed"]
    try:
        gate.execute_action(proposal.id, token=proposal.approval_token)
        raise AssertionError("token must be single-use")
    except PermissionError:
        pass


def test_expired_approval_cannot_execute():
    gate = make_secure_gate(ttl=-1)
    proposal = gate.propose_action("REQ-1", "grant_access", "needed")
    proposal = gate.decide(proposal.id, "Lead", approve=True)
    try:
        gate.execute_action(proposal.id, token=proposal.approval_token)
        raise AssertionError("expired approval should fail")
    except PermissionError:
        pass


def test_critical_action_needs_two_distinct_approvers():
    gate = make_secure_gate()
    proposal = gate.propose_action("REQ-1", "delete_customer_record", "cleanup")
    assert proposal.risk == "critical"
    proposal = gate.decide(proposal.id, "Lead", approve=True)
    assert proposal.status == "pending"
    proposal = gate.decide(proposal.id, "Lead", approve=True)
    assert proposal.status == "pending"  # same approver twice does not count
    proposal = gate.decide(proposal.id, "Data Owner", approve=True)
    assert proposal.status == "approved"
