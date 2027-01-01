"""The advisor: a sub-agent that prepares the human's decision, never makes it.

Where it sits, and why: the deterministic policy (policy.py) settles the
clear cases instantly, with no model calls and nothing to inject into.
What remains is the ambiguous middle, and that is where a sub-agent earns
its tokens: it reads the context around a pending proposal and hands the
human a short brief, so the decision takes seconds instead of a search
through old tickets.

The advisor has no decision power by design. It cannot approve, reject
or execute anything, and the gate does not accept its word as an
approval. A model that can be talked into things by the very text it is
checking must never hold the keys; it can only lay out the evidence.

This implementation builds the brief from the gate's own records (past
proposals, their outcomes, the requester's history), so it runs with no
model at all. In production the same brief is where a language model
plugs in, summarising linked tickets and flagging anomalies, for the
pending cases only, which keeps the token spend small and bounded.
"""

from __future__ import annotations


def build_brief(gate, proposal) -> dict:
    """Assemble the decision brief for one pending proposal."""
    request = gate.requests[proposal.request_id]
    history = [p for p in gate.proposals.values() if p.id != proposal.id]
    same_action = [p for p in history if p.action == proposal.action]
    same_requester = [p for p in history
                      if gate.requests[p.request_id].requester == request.requester]
    decided = [p for p in same_action if p.status in ("executed", "rejected")]
    flags = []
    if proposal.risk == "critical":
        flags.append("Critical action: two distinct approvers are required.")
    if any(p.status == "rejected" for p in same_requester):
        flags.append("This requester has a rejected proposal on record.")
    if request.users > 10:
        flags.append(f"Wide scope: {request.users} users are affected.")
    return {
        "proposal_id": proposal.id,
        "action": proposal.action,
        "risk": proposal.risk,
        "requester": request.requester,
        "scope_users": request.users,
        "agent_reason": proposal.reason,
        "similar_past": {
            "same_action_total": len(same_action),
            "same_action_executed": sum(1 for p in decided if p.status == "executed"),
            "same_action_rejected": sum(1 for p in decided if p.status == "rejected"),
            "requester_proposals": len(same_requester),
        },
        "flags": flags,
        "note": "Prepared by the advisor sub-agent. The decision belongs "
                "to the human approver; this brief is evidence, not a verdict.",
    }
