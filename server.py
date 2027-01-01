"""A minimal MCP server for the Agent Approval Gate.

Speaks the Model Context Protocol (JSON-RPC 2.0 over stdio) using only the
Python standard library, so it runs anywhere with no installs.

Tools exposed:
  Read tools (run immediately, logged):
    - list_requests
    - get_request
    - estimate_effort
  Write path (gated):
    - propose_action   -> creates a pending proposal, executes nothing
    - execute_action   -> runs only if a human approved the proposal

Human decisions are made out-of-band with approve.py, exactly like a real
deployment where the approver is not the agent.

Run it:  python3 server.py
Then send JSON-RPC lines on stdin (see RUN.md for a copy-paste session).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from gate import ApprovalGate, load_requests

BASE = Path(__file__).parent
gate = ApprovalGate(load_requests(BASE / "data" / "requests.json"),
                    BASE / "audit.jsonl",
                    state_path=BASE / "proposals.json",
                    approval_secret="demo-secret-change-me")

TOOLS = [
    {
        "name": "list_requests",
        "description": "List all demo service requests (read-only).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_request",
        "description": "Get one request by id (read-only).",
        "inputSchema": {
            "type": "object",
            "properties": {"request_id": {"type": "string"}},
            "required": ["request_id"],
        },
    },
    {
        "name": "estimate_effort",
        "description": "Estimate effort in hours for a request (read-only).",
        "inputSchema": {
            "type": "object",
            "properties": {"request_id": {"type": "string"}},
            "required": ["request_id"],
        },
    },
    {
        "name": "propose_action",
        "description": "Propose a WRITE action. Creates a pending proposal; "
                       "nothing is executed until a human approves it.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "request_id": {"type": "string"},
                "action": {"type": "string"},
                "reason": {"type": "string"},
            },
            "required": ["request_id", "action", "reason"],
        },
    },
    {
        "name": "execute_action",
        "description": "Execute a previously proposed action. Fails unless a "
                       "human approved the proposal first.",
        "inputSchema": {
            "type": "object",
            "properties": {"proposal_id": {"type": "string"},
                           "token": {"type": "string",
                                     "description": "The signed, single-use approval token issued when the proposal was approved."}},
            "required": ["proposal_id"],
        },
    },
]


def call_tool(name: str, args: dict):
    if name == "list_requests":
        return gate.list_requests()
    if name == "get_request":
        return gate.get_request(args["request_id"])
    if name == "estimate_effort":
        return {"request_id": args["request_id"],
                "estimated_hours": gate.estimate(args["request_id"])}
    if name == "propose_action":
        p = gate.propose_action(args["request_id"], args["action"], args["reason"])
        return {"proposal_id": p.id, "status": p.status,
                "note": "Pending. A human must approve before execution."}
    if name == "execute_action":
        return gate.execute_action(args["proposal_id"], token=args.get("token"))
    raise ValueError(f"Unknown tool: {name}")


def handle(message: dict) -> dict | None:
    method = message.get("method", "")
    msg_id = message.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "agent-approval-gate", "version": "1.0.0"},
        }}
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        params = message.get("params", {})
        try:
            result = call_tool(params.get("name", ""),
                               params.get("arguments", {}))
            text = json.dumps(result, ensure_ascii=False, indent=2)
            return {"jsonrpc": "2.0", "id": msg_id, "result": {
                "content": [{"type": "text", "text": text}]}}
        except Exception as exc:  # surface errors the MCP way
            return {"jsonrpc": "2.0", "id": msg_id, "result": {
                "content": [{"type": "text", "text": f"Error: {exc}"}],
                "isError": True}}
    return {"jsonrpc": "2.0", "id": msg_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"}}


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        response = handle(json.loads(line))
        if response is not None:
            print(json.dumps(response), flush=True)


if __name__ == "__main__":
    main()
