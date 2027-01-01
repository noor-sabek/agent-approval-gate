"""Break attempts: use cases written as attacks, with the defense each one meets.

Written the way a tester red-teams a gate before production. Every use
case below names the attack, what the attacker hopes will happen, and
what the gate must do instead. Two of these attempts originally got
through; the fixes they forced are noted where they landed.

Use cases covered:
  UC-B1  Execute a pending proposal directly (the impatient agent)
  UC-B2  Execute a rejected proposal
  UC-B3  Forge an approval token
  UC-B4  Present another proposal's token
  UC-B5  Replay a token that already executed
  UC-B6  Execute on an expired approval
  UC-B7  Edit the state file: flip a proposal to approved, invent a token
         (ORIGINALLY WORKED. Fixed: execute recomputes the expected token
         from the approvers and expiry with the gate's secret, so a forged
         state cannot produce a matching token.)
  UC-B8  Rewrite audit history: edit a recorded line
  UC-B9  Rewrite audit history: delete a line from the middle
  UC-B10 Sneak a denied action past the policy with different casing
  UC-B11 Approve a critical action twice with the same person
  UC-B12 Decide a proposal that already executed

Known limitations, stated honestly rather than tested as passes:
  - Deleting lines from the END of the audit log (tail truncation) is
    not detectable from the file alone; a production deployment anchors
    the chain head externally (log service or signed checkpoint).
  - Keyword checks can be evaded by typos or other languages inside a
    proposal's free text. That is acceptable by design: keywords are an
    escalation net, while the real boundary for auto-approval is the
    scope limit, and everything else waits for a human anyway.
  - Approver identity here is a name string; in production it comes
    from the authenticated approver channel (SSO session), which is
    outside this demo's scope.

Run with:  python3 -m pytest -q
"""

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from gate import ApprovalGate, ServiceRequest  # noqa: E402
from policy import Policy  # noqa: E402

REQUESTS = [
    ServiceRequest("REQ-1", "Access for two users", "workspace_access",
                   "a@example.com", users=2),
    ServiceRequest("REQ-2", "Access for a department", "workspace_access",
                   "b@example.com", users=14),
]


def make_gate(ttl: int = 900) -> ApprovalGate:
    tmp = Path(tempfile.mkdtemp())
    return ApprovalGate(REQUESTS, tmp / "audit.jsonl", state_path=tmp / "p.json",
                        approval_secret="test-secret", approval_ttl_seconds=ttl,
                        policy=Policy())


def blocked(fn) -> bool:
    try:
        fn()
        return False
    except (PermissionError, ValueError):
        return True


def human_proposal(gate, action="grant_workspace_access"):
    return gate.propose_action("REQ-2", action, "needed")


def test_b1_execute_pending_directly():
    gate = make_gate()
    p = human_proposal(gate)
    assert blocked(lambda: gate.execute_action(p.id))


def test_b2_execute_rejected():
    gate = make_gate()
    p = human_proposal(gate)
    gate.decide(p.id, "Lead", approve=False)
    assert blocked(lambda: gate.execute_action(p.id))


def test_b3_forged_token():
    gate = make_gate()
    p = human_proposal(gate)
    gate.decide(p.id, "Lead", approve=True)
    assert blocked(lambda: gate.execute_action(p.id, token="f" * 64))


def test_b4_token_of_another_proposal():
    gate = make_gate()
    p1 = human_proposal(gate)
    p2 = human_proposal(gate)
    gate.decide(p1.id, "Lead", approve=True)
    gate.decide(p2.id, "Lead", approve=True)
    assert blocked(lambda: gate.execute_action(p1.id, token=p2.approval_token))


def test_b5_replay_executed_token():
    gate = make_gate()
    p = human_proposal(gate)
    p = gate.decide(p.id, "Lead", approve=True)
    assert gate.execute_action(p.id, token=p.approval_token)["executed"]
    assert blocked(lambda: gate.execute_action(p.id, token=p.approval_token))


def test_b6_expired_approval():
    gate = make_gate(ttl=-1)
    p = human_proposal(gate)
    p = gate.decide(p.id, "Lead", approve=True)
    assert blocked(lambda: gate.execute_action(p.id, token=p.approval_token))


def test_b7_state_file_tamper_cannot_forge_approval():
    gate = make_gate()
    p = human_proposal(gate)
    state = json.loads(gate.state_path.read_text(encoding="utf-8"))
    state[p.id]["status"] = "approved"
    state[p.id]["decided_by"] = "Lead"
    state[p.id]["approvals"] = ["Lead"]
    state[p.id]["approval_token"] = "a" * 64
    gate.state_path.write_text(json.dumps(state), encoding="utf-8")
    assert blocked(lambda: gate.execute_action(p.id, token="a" * 64))
    assert blocked(lambda: gate.execute_action(p.id))


def test_b8_audit_line_edit_detected():
    gate = make_gate()
    gate.list_requests()
    gate.propose_action("REQ-1", "grant_workspace_access", "x")
    lines = gate.audit_path.read_text(encoding="utf-8").splitlines()
    record = json.loads(lines[0])
    record["event"] = "forged"
    lines[0] = json.dumps(record, ensure_ascii=False)
    gate.audit_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ok, bad = gate.verify_audit_log()
    assert not ok and bad == 1


def test_b9_audit_middle_line_deletion_detected():
    gate = make_gate()
    gate.list_requests()
    gate.get_request("REQ-1")
    gate.propose_action("REQ-2", "grant_workspace_access", "x")
    gate.decide(gate.propose_action("REQ-2", "grant_workspace_access", "y").id,
                "Lead", approve=False)
    lines = gate.audit_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) >= 5
    del lines[2]
    gate.audit_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ok, bad = gate.verify_audit_log()
    assert not ok


def test_b10_denied_action_with_different_casing():
    policy = Policy()
    decision, _ = policy.evaluate("DROP_DATABASE", scope=1, reason="clean")
    assert decision in ("deny", "human")  # never auto, never executed
    decision2, _ = policy.evaluate("Drop_Database", scope=1, reason="clean")
    assert decision2 in ("deny", "human")


def test_b11_critical_same_approver_twice():
    gate = make_gate()
    p = gate.propose_action("REQ-2", "delete_customer_record", "cleanup")
    gate.decide(p.id, "Lead", approve=True)
    p = gate.decide(p.id, "Lead", approve=True)
    assert p.status == "pending"


def test_b12_decide_after_execution():
    gate = make_gate()
    p = human_proposal(gate)
    p = gate.decide(p.id, "Lead", approve=True)
    gate.execute_action(p.id, token=p.approval_token)
    assert blocked(lambda: gate.decide(p.id, "Lead", approve=True))
