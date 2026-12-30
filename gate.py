"""Core logic for the Agent Approval Gate.

The idea in one sentence: an AI agent may *read* freely, but any *write*
action must be proposed first and approved by a human before it runs.

This module is deliberately small and dependency-free so the whole flow
can be read in a few minutes:

    read action   -> executed immediately, written to the audit log
    write action  -> propose -> human approve/reject -> execute (or not)

Every step is appended to an audit log (JSON Lines), so there is always
a record of who proposed what, who decided, and what actually ran.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path

# ---------------------------------------------------------------------------
# Demo data model
# ---------------------------------------------------------------------------

# Effort estimate (hours) by request type and team size.
# In a real deployment this table is configuration owned by the team lead.
EFFORT_TABLE = {
    "workspace_access": {3: 1, 8: 2, 20: 4, 10**9: 8},
    "new_project": {10**9: 24},
    "custom_field": {10**9: 4},
    "report_export": {10**9: 2},
}


def estimate_effort(request_type: str, users: int) -> int:
    """Return estimated effort in hours for a request."""
    tiers = EFFORT_TABLE.get(request_type)
    if tiers is None:
        raise ValueError(f"Unknown request type: {request_type}")
    for limit in sorted(tiers):
        if users <= limit:
            return tiers[limit]
    return tiers[max(tiers)]


@dataclass
class ServiceRequest:
    id: str
    title: str
    request_type: str
    requester: str
    users: int
    details: str = ""


@dataclass
class Proposal:
    id: str
    request_id: str
    action: str               # what the agent wants to do (the write)
    reason: str               # why the agent thinks it should happen
    status: str = "pending"   # pending | approved | rejected | executed
    decided_by: str | None = None
    created_at: float = field(default_factory=time.time)


# ---------------------------------------------------------------------------
# The gate
# ---------------------------------------------------------------------------

class ApprovalGate:
    """Holds requests and proposals, enforces the approval rule, audits all."""

    def __init__(self, requests: list[ServiceRequest], audit_path: Path,
                 state_path: Path | None = None):
        self.requests = {r.id: r for r in requests}
        self.proposals: dict[str, Proposal] = {}
        self.audit_path = audit_path
        # Optional shared state file: lets the MCP server process and the
        # human approver's CLI (approve.py) work on the same proposals,
        # exactly like a real deployment where the approver is a different
        # person/process than the agent.
        self.state_path = state_path
        self._load_state()

    # -- shared state (server process <-> approver CLI) ----------------------
    def _save_state(self) -> None:
        if self.state_path is None:
            return
        data = {pid: asdict(p) for pid, p in self.proposals.items()}
        self.state_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def _load_state(self) -> None:
        if self.state_path is None or not self.state_path.exists():
            return
        data = json.loads(self.state_path.read_text(encoding="utf-8"))
        for pid, row in data.items():
            self.proposals[pid] = Proposal(**row)

    # -- audit -------------------------------------------------------------
    def _audit(self, event: str, **fields) -> None:
        record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": event, **fields}
        with self.audit_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    # -- read actions: free, but logged ------------------------------------
    def list_requests(self) -> list[dict]:
        self._audit("read", tool="list_requests")
        return [asdict(r) for r in self.requests.values()]

    def get_request(self, request_id: str) -> dict:
        self._audit("read", tool="get_request", request_id=request_id)
        return asdict(self._require_request(request_id))

    def estimate(self, request_id: str) -> int:
        req = self._require_request(request_id)
        hours = estimate_effort(req.request_type, req.users)
        self._audit("read", tool="estimate_effort", request_id=request_id, hours=hours)
        return hours

    # -- write actions: gated ----------------------------------------------
    def propose_action(self, request_id: str, action: str, reason: str) -> Proposal:
        """An agent proposes a write. Nothing is executed yet."""
        self._require_request(request_id)
        proposal = Proposal(
            id="prop-" + uuid.uuid4().hex[:8],
            request_id=request_id,
            action=action,
            reason=reason,
        )
        self.proposals[proposal.id] = proposal
        self._save_state()
        self._audit("propose", proposal_id=proposal.id, request_id=request_id,
                    action=action)
        return proposal

    def decide(self, proposal_id: str, approver: str, approve: bool) -> Proposal:
        """A human approves or rejects a pending proposal."""
        self._load_state()
        proposal = self._require_proposal(proposal_id)
        if proposal.status != "pending":
            raise ValueError(f"Proposal {proposal_id} is already {proposal.status}")
        proposal.status = "approved" if approve else "rejected"
        proposal.decided_by = approver
        self._save_state()
        self._audit("decision", proposal_id=proposal_id,
                    decision=proposal.status, by=approver)
        return proposal

    def execute_action(self, proposal_id: str) -> dict:
        """Run the write — only if a human approved it first."""
        self._load_state()
        proposal = self._require_proposal(proposal_id)
        if proposal.status != "approved":
            self._audit("execute_blocked", proposal_id=proposal_id,
                        status=proposal.status)
            raise PermissionError(
                f"Refused: proposal {proposal_id} is '{proposal.status}'. "
                "Write actions need a human approval first."
            )
        # In a real deployment this is where the scoped API call happens
        # (e.g. an ALM or board API) with a short-lived, least-privilege token.
        result = {
            "proposal_id": proposal_id,
            "request_id": proposal.request_id,
            "action": proposal.action,
            "executed": True,
            "note": "Demo executor: no real system was changed.",
        }
        proposal.status = "executed"
        self._save_state()
        self._audit("execute", **result)
        return result

    # -- helpers -------------------------------------------------------------
    def _require_request(self, request_id: str) -> ServiceRequest:
        try:
            return self.requests[request_id]
        except KeyError:
            raise ValueError(f"Unknown request id: {request_id}") from None

    def _require_proposal(self, proposal_id: str) -> Proposal:
        try:
            return self.proposals[proposal_id]
        except KeyError:
            raise ValueError(f"Unknown proposal id: {proposal_id}") from None


def load_requests(path: Path) -> list[ServiceRequest]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [ServiceRequest(**row) for row in data]
