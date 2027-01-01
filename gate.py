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

import hashlib
import hmac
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


# Actions with these prefixes are treated as critical: irreversible or
# leaving the organisation. Critical proposals need two distinct human
# approvers (four eyes) before they can execute.
CRITICAL_PREFIXES = ("delete_", "send_external_")


def classify_risk(action: str) -> str:
    """Return 'critical' for irreversible / external actions, else 'standard'."""
    return "critical" if action.lower().startswith(CRITICAL_PREFIXES) else "standard"


@dataclass
class Proposal:
    id: str
    request_id: str
    action: str               # what the agent wants to do (the write)
    reason: str               # why the agent thinks it should happen
    status: str = "pending"   # pending | approved | rejected | executed
    decided_by: str | None = None
    created_at: float = field(default_factory=time.time)
    # Security layer
    risk: str = "standard"                       # standard | critical
    approvals: list = field(default_factory=list)  # distinct approver names
    approval_token: str | None = None            # HMAC token, set on approval
    expires_at: float | None = None              # approval expiry (epoch)


# ---------------------------------------------------------------------------
# The gate
# ---------------------------------------------------------------------------

class ApprovalGate:
    """Holds requests and proposals, enforces the approval rule, audits all."""

    def __init__(self, requests: list[ServiceRequest], audit_path: Path,
                 state_path: Path | None = None,
                 approval_secret: str | None = None,
                 approval_ttl_seconds: int = 900,
                 policy=None):
        self.requests = {r.id: r for r in requests}
        self.proposals: dict[str, Proposal] = {}
        self.audit_path = audit_path
        # Optional shared state file: lets the MCP server process and the
        # human approver's CLI (approve.py) work on the same proposals,
        # exactly like a real deployment where the approver is a different
        # person/process than the agent.
        self.state_path = state_path
        # Security layer: when a secret is configured, a completed approval
        # issues a signed, single-use token that expires after the TTL, and
        # execute_action demands it. The secret belongs to the gate service,
        # never to the agent.
        self.approval_secret = approval_secret
        self.approval_ttl_seconds = approval_ttl_seconds
        # Optional predefined policy (see policy.py): proposals inside the
        # pre-approved allowance are decided by the policy itself, proposals
        # on the denylist are refused, and only the rest wait for a human.
        self.policy = policy
        self._last_audit_hash = self._read_last_audit_hash()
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

    # -- audit: append-only, hash-chained so edits are detectable ---------
    def _read_last_audit_hash(self) -> str:
        if not self.audit_path.exists():
            return "GENESIS"
        last = "GENESIS"
        with self.audit_path.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        last = json.loads(line).get("hash", last)
                    except json.JSONDecodeError:
                        pass
        return last

    @staticmethod
    def _record_hash(record: dict) -> str:
        canonical = json.dumps(record, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _audit(self, event: str, **fields) -> None:
        record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": event,
                  "prev_hash": self._last_audit_hash, **fields}
        record["hash"] = self._record_hash(record)
        self._last_audit_hash = record["hash"]
        with self.audit_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    def verify_audit_log(self) -> tuple[bool, int | None]:
        """Recompute the hash chain. Returns (ok, first_bad_line_or_None).

        Any edit, deletion or reordering of a past record breaks the chain
        at that line, so a quietly rewritten history is detectable.
        """
        if not self.audit_path.exists():
            return True, None
        prev = "GENESIS"
        with self.audit_path.open(encoding="utf-8") as fh:
            for i, line in enumerate(fh, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    return False, i
                stored = record.pop("hash", None)
                if record.get("prev_hash") != prev or stored is None:
                    return False, i
                if self._record_hash(record) != stored:
                    return False, i
                prev = stored
        return True, None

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
            risk=classify_risk(action),
        )
        self.proposals[proposal.id] = proposal
        self._audit("propose", proposal_id=proposal.id, request_id=request_id,
                    action=action, risk=proposal.risk)
        if self.policy is not None:
            request = self._require_request(request_id)
            decision, why = self.policy.evaluate(
                action, scope=request.users, reason=reason)
            if decision == "auto":
                proposal.status = "approved"
                proposal.decided_by = "policy"
                proposal.approvals = ["policy:auto"]
                self._audit("policy_auto_approve", proposal_id=proposal.id,
                            action=action, why=why)
            elif decision == "deny":
                proposal.status = "rejected"
                proposal.decided_by = "policy"
                self._audit("policy_deny", proposal_id=proposal.id,
                            action=action, why=why)
        self._save_state()
        return proposal

    def _issue_token(self, proposal: Proposal) -> str:
        payload = f"{proposal.id}|{','.join(proposal.approvals)}|{proposal.expires_at}"
        return hmac.new(self.approval_secret.encode("utf-8"),
                        payload.encode("utf-8"), hashlib.sha256).hexdigest()

    def decide(self, proposal_id: str, approver: str, approve: bool) -> Proposal:
        """A human approves or rejects a pending proposal.

        Standard actions need one approver. Critical actions need two
        distinct approvers; the first approval is recorded and the proposal
        stays pending until the second arrives. Any rejection closes the
        proposal immediately. A completed approval issues a signed,
        single-use token with an expiry when the gate has a secret.
        """
        self._load_state()
        proposal = self._require_proposal(proposal_id)
        if proposal.status != "pending":
            raise ValueError(f"Proposal {proposal_id} is already {proposal.status}")
        if not approve:
            proposal.status = "rejected"
            proposal.decided_by = approver
            self._save_state()
            self._audit("decision", proposal_id=proposal_id,
                        decision="rejected", by=approver)
            return proposal
        if approver not in proposal.approvals:
            proposal.approvals.append(approver)
        if proposal.decided_by is None:
            proposal.decided_by = approver
        needed = 2 if proposal.risk == "critical" else 1
        if len(proposal.approvals) < needed:
            self._save_state()
            self._audit("decision_partial", proposal_id=proposal_id,
                        approvals=list(proposal.approvals), needed=needed,
                        by=approver)
            return proposal
        proposal.status = "approved"
        if self.approval_secret:
            proposal.expires_at = time.time() + self.approval_ttl_seconds
            proposal.approval_token = self._issue_token(proposal)
        self._save_state()
        self._audit("decision", proposal_id=proposal_id,
                    decision="approved", by=approver,
                    approvals=list(proposal.approvals))
        return proposal

    def execute_action(self, proposal_id: str, token: str | None = None) -> dict:
        """Run the write — only if a human approved it first.

        When the approval issued a token, the caller must present it: the
        token is signed, bound to this proposal and its approvers, expires,
        and works once, because executing flips the status to executed.
        """
        self._load_state()
        proposal = self._require_proposal(proposal_id)
        if proposal.status != "approved":
            self._audit("execute_blocked", proposal_id=proposal_id,
                        status=proposal.status)
            raise PermissionError(
                f"Refused: proposal {proposal_id} is '{proposal.status}'. "
                "Write actions need a human approval first."
            )
        # A human-approved proposal must carry its signed token whenever
        # the gate has a secret. The expected token is recomputed here
        # from the proposal's approvers and expiry, so editing the state
        # file (flipping a status, inventing a token) cannot forge one:
        # without the secret, the recomputation will not match.
        human_approved = (proposal.decided_by not in (None, "policy")
                          or (proposal.approvals
                              and proposal.approvals[0] != "policy:auto"))
        if self.approval_secret and human_approved:
            expected = self._issue_token(proposal) if proposal.approval_token else None
            if (token is None or proposal.approval_token is None
                    or not hmac.compare_digest(token, proposal.approval_token)
                    or expected is None
                    or not hmac.compare_digest(token, expected)):
                self._audit("execute_blocked", proposal_id=proposal_id,
                            status="bad_token")
                raise PermissionError(
                    "Refused: missing or invalid approval token. "
                    "The signed token issued at approval time is required."
                )
            if proposal.expires_at is not None and time.time() > proposal.expires_at:
                self._audit("execute_blocked", proposal_id=proposal_id,
                            status="approval_expired")
                raise PermissionError(
                    "Refused: the approval has expired. "
                    "Ask a human to approve the proposal again."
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
