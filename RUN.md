# How to run — Agent Approval Gate

The simplest steps. You need only **Python 3** (already installed on most
computers). Nothing to install, no accounts, no keys.

## Step 1 — Open a terminal in this folder

```bash
cd agent-approval-gate
```

## Step 2 — Run the demo

```bash
python3 demo.py
```

You will see the whole story in a few seconds:

1. The agent reads the requests (allowed, logged).
2. The agent proposes a change.
3. The agent tries to run it immediately — **the gate blocks it**.
4. A human approves.
5. The agent runs it — success.

## Step 3 — Look at the audit log

```bash
cat audit.jsonl
```

Every read, proposal, decision and execution is one line. This is the
proof trail.

## Step 4 — Try the human side yourself

```bash
python3 approve.py list
```

This shows all proposals and their status (`pending`, `approved`,
`rejected`, `executed`).

## Step 5 (optional) — Talk to the MCP server

The server speaks the Model Context Protocol over stdin/stdout.
Start it and paste the lines below one at a time:

```bash
python3 server.py
```

```json
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}
{"jsonrpc":"2.0","id":2,"method":"tools/list"}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"list_requests","arguments":{}}}
```

Press `Ctrl+C` to stop the server.

To approve a proposal the agent created through the server, open a
**second terminal** in the same folder and run:

```bash
python3 approve.py list
python3 approve.py approve prop-xxxxxxxx --by "Your Name"
```

(Replace `prop-xxxxxxxx` with the real proposal id from the list.)

## Step 6 (optional) — Run the tests

```bash
python3 tests/test_gate.py
```

Expected result: `All tests passed.`

## Start fresh

To reset the demo state, delete the two generated files and run again:

```bash
rm -f audit.jsonl proposals.json
```
