"""Predefined policy for the Agent Approval Gate.

Production thinking, in code: not every write deserves to wake a human,
and no write should need an LLM call to be judged. The policy is a small
set of explicit rules, checked with plain keyword and limit matching.
It costs no tokens, runs in microseconds, and its decisions are fully
auditable, because every rule is written down in advance.

Three outcomes for a proposed write:

    auto   -> inside the pre-approved allowance (action allowlist plus a
              scope limit). Executed without waiting for a human, and
              recorded in the audit log as a policy decision.
    human  -> outside the allowance, or flagged by a keyword. Goes to
              the gate exactly as before.
    deny   -> on the hard denylist. Blocked outright, no approver can
              wave it through the normal flow.

The scope limit uses the request's user count in this demo data model;
in production it would be whatever the action's blast radius is measured
in: records touched, amount, recipients, and so on.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Keywords that always escalate a proposal to a human, wherever they
# appear in the action, the target or the agent's stated reason.
ESCALATE_KEYWORDS = (
    "permanent", "irreversible", "all records", "external",
    "delete", "drop", "purge", "wipe",
)

# Actions that are never auto-approved and never executed through the
# normal flow, whatever the agent claims.
DENY_ACTIONS = ("drop_database", "purge_all", "wipe_storage")


@dataclass
class PolicyRule:
    action_prefix: str
    max_scope: int          # auto-approve only at or below this scope
    name: str = ""


@dataclass
class Policy:
    rules: list[PolicyRule] = field(default_factory=lambda: [
        # Small, everyday writes run on their own, up to the limit.
        PolicyRule("grant_workspace_access", max_scope=5,
                   name="small access grants"),
        PolicyRule("create_project", max_scope=1,
                   name="single project creation"),
    ])
    escalate_keywords: tuple = ESCALATE_KEYWORDS
    deny_actions: tuple = DENY_ACTIONS

    def evaluate(self, action: str, scope: int, reason: str = "",
                 target: str = "") -> tuple[str, str]:
        """Return (decision, why) for a proposed write.

        decision is one of "auto", "human", "deny". Pure rule and keyword
        matching on purpose: deterministic, explainable, zero model calls.
        """
        action_key = action.lower()
        if action_key in self.deny_actions:
            return "deny", f"{action} is on the hard denylist"
        haystack = f"{action} {reason} {target}".lower()
        for keyword in self.escalate_keywords:
            if keyword in haystack:
                return "human", f"keyword '{keyword}' always needs a human"
        for rule in self.rules:
            if action_key.startswith(rule.action_prefix):
                if scope <= rule.max_scope:
                    return "auto", (f"rule '{rule.name}': {action} at scope "
                                    f"{scope} is within the pre-approved "
                                    f"limit of {rule.max_scope}")
                return "human", (f"rule '{rule.name}': scope {scope} exceeds "
                                 f"the pre-approved limit of {rule.max_scope}")
        return "human", "no pre-approved rule covers this action"
