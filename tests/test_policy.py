"""Tests for the predefined policy and the advisor brief.
Run with:  python3 -m pytest -q"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from advisor import build_brief  # noqa: E402
from gate import ApprovalGate, ServiceRequest  # noqa: E402
from policy import Policy  # noqa: E402

REQUESTS = [
    ServiceRequest("REQ-1", "Access for two users", "workspace_access",
                   "a@example.com", users=2),
    ServiceRequest("REQ-2", "Access for a department", "workspace_access",
                   "b@example.com", users=14),
]


def make_gate() -> ApprovalGate:
    tmp = Path(tempfile.mkdtemp())
    return ApprovalGate(REQUESTS, tmp / "audit.jsonl", state_path=tmp / "p.json",
                        approval_secret="test-secret", policy=Policy())


def test_small_write_is_auto_approved_and_runs():
    gate = make_gate()
    p = gate.propose_action("REQ-1", "grant_workspace_access", "needed")
    assert p.status == "approved" and p.decided_by == "policy"
    assert gate.execute_action(p.id)["executed"] is True


def test_write_over_the_limit_waits_for_a_human():
    gate = make_gate()
    p = gate.propose_action("REQ-2", "grant_workspace_access", "needed")
    assert p.status == "pending"


def test_keyword_always_escalates_to_a_human():
    policy = Policy()
    decision, why = policy.evaluate("grant_workspace_access", scope=2,
                                    reason="permanent access for the team")
    assert decision == "human" and "permanent" in why


def test_denied_action_is_refused_outright():
    gate = make_gate()
    p = gate.propose_action("REQ-1", "drop_database", "clean start")
    assert p.status == "rejected" and p.decided_by == "policy"


def test_advisor_brief_informs_but_never_decides():
    gate = make_gate()
    p = gate.propose_action("REQ-2", "grant_workspace_access", "needed")
    brief = build_brief(gate, p)
    assert brief["proposal_id"] == p.id
    assert brief["scope_users"] == 14
    assert any("Wide scope" in flag for flag in brief["flags"])
    assert p.status == "pending"  # the brief changed nothing
