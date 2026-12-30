# Agent Approval Gate

**A human-in-the-loop approval layer for AI agents, built on MCP.**

AI agents are great at reading information and preparing actions. The risky
moment is the *write*: granting access, creating a project, changing data.
This project puts a gate exactly there:

> **Reads pass freely (and are logged). Writes are proposed by the agent,
> approved by a human, and only then executed — with a full audit trail.**

![Status](https://img.shields.io/badge/status-demo-blue) ![Python](https://img.shields.io/badge/python-3.10%2B-green) ![Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen)

## Why this exists

In enterprise environments, "let the agent do it" is not an acceptable
security model. Teams need three things before an agent may change a real
system:

1. **A decision point** — a human sees *what* will change and *why*, before it happens.
2. **Least privilege** — the agent itself holds no write credentials; execution happens only after approval.
3. **Proof** — an append-only audit log of every read, proposal, decision and execution.

The Agent Approval Gate is a small, readable reference implementation of
that pattern. It is the decision layer that sits *above* an MCP gateway:
the gateway controls which tools an agent can reach; this layer controls
which **decisions** are allowed to become actions.

## How it works

```mermaid
flowchart LR
  A[AI Agent] -->|read tools: free, logged| G{Approval Gate}
  A -->|propose_action| G
  G -->|pending proposal| H[Human Approver]
  H -->|approve| G
  H -->|reject| X[Closed, never executes]
  G -->|approved only| E[Executor - scoped write]
  G -.-> L[(Audit Log)]
  E -.-> L
```

- **Read tools** (`list_requests`, `get_request`, `estimate_effort`) run immediately.
- **`propose_action`** creates a pending proposal. Nothing is executed.
- **The human** approves or rejects out-of-band (`approve.py`) — the approver is a different actor than the agent, as in real deployments.
- **`execute_action`** refuses to run unless the proposal is approved. Rejected or pending proposals can never execute.
- **Every step** is appended to `audit.jsonl`.

## Tech stack

- **Python 3.10+**, standard library only — zero installs.
- **MCP** (Model Context Protocol), JSON-RPC 2.0 over stdio, implemented from scratch in `server.py` so the protocol is fully visible.
- Demo dataset: fictional IT service requests in `data/requests.json`. No real data.

## Project layout

| File | What it is |
|---|---|
| `gate.py` | The core: requests, proposals, the approval rule, the audit log |
| `server.py` | The MCP server exposing the tools to any MCP client |
| `demo.py` | A one-command walkthrough of the whole story |
| `approve.py` | The human approver's CLI (list / approve / reject) |
| `data/requests.json` | Demo service requests |
| `tests/test_gate.py` | Tests for the gate rules |

## Quick start

See **[RUN.md](RUN.md)** — step-by-step, no prior knowledge needed.

The short version:

```bash
python3 demo.py        # watch the full flow: propose -> blocked -> approve -> execute
python3 -m pytest -q   # run the tests (or: python3 tests/test_gate.py)
```

## Design notes

- **Fatigue-aware by design:** the gate records who approved what and how often; in production this data drives risk-tiered friction (extra confirmation for unusual approvals), instead of training approvers to click "approve" blindly.
- **Drift-safe execution:** an approval is bound to a specific proposal; if the underlying request changes, the proposal should be re-issued, not executed stale.
- **Executor is a stub on purpose:** in production it would call a scoped API (ALM, boards, ITSM) with a short-lived token. The gate — the interesting part — is complete.

## Roadmap

- Risk tiers: auto-log low-risk writes, gate sensitive ones (already the read/write split; finer tiers next)
- Approval expiry and single-use enforcement
- Webhook executor for board-based approvals
- Pluggable executors (REST, Monday-style boards, ITSM)

## License

MIT
