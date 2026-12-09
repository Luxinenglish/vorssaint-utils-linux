# SPDX-License-Identifier: GPL-3.0-or-later
import io
import json

from traykit import mcp
from traykit.services import island


def run(*messages, garbage=""):
    out = io.StringIO()
    mcp.serve(io.StringIO("".join(json.dumps(m) + "\n" for m in messages) + garbage), out)
    return [json.loads(line) for line in out.getvalue().splitlines()]


def test_handshake_and_tools():
    replies = run(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "nope"},
        garbage="not json\n",
    )
    assert replies[0]["result"]["protocolVersion"] == "2025-06-18"
    assert replies[0]["result"]["capabilities"]["tools"] == {"listChanged": False}
    assert [t["name"] for t in replies[1]["result"]["tools"]] == ["notify"]
    assert replies[2]["error"]["code"] == -32601
    assert replies[3]["error"]["code"] == -32700  # the line that is not JSON


def test_notify_tool(monkeypatch):
    sent = []
    monkeypatch.setattr(island, "send", lambda *a: sent.append(a) or "island")
    [reply] = run({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                   "params": {"name": "notify", "arguments": {"title": "Build done", "kind": "done"}}})
    assert reply["result"]["isError"] is False
    assert sent == [("Build done", "", "done")]


def test_notify_errors(monkeypatch):
    def fail(*_a):
        raise island.NotifyError("no bus")
    monkeypatch.setattr(island, "send", fail)
    [bad_tool, failed] = run(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "other"}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "notify", "arguments": {"title": "x"}}},
    )
    assert bad_tool["error"]["code"] == -32602
    assert failed["result"]["isError"] is True


def test_send_needs_a_title():
    try:
        island.send("   ")
    except island.NotifyError:
        return
    raise AssertionError("an empty title should be refused")
