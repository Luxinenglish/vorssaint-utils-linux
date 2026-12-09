# SPDX-License-Identifier: GPL-3.0-or-later
"""A small MCP server over stdio: lets an AI assistant post messages to the island.

Register it with Claude Code:  claude mcp add traykit -- traykit mcp
"""

from __future__ import annotations

import json
import sys
from typing import Any, TextIO

from traykit import __version__
from traykit.services import island

PROTOCOL = "2025-06-18"

NOTIFY_TOOL = {
    "name": "notify",
    "title": "Notify in the island",
    "description": (
        "Show a short message in the Traykit island, in the middle of the top bar of the user's "
        "screen. Use it when a long task is finished, when you need the user's input or approval, "
        "or when something failed, so they notice without watching the terminal. Keep the title "
        "short (a few words); put details in the body."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "A few words, shown in the top bar.", "maxLength": 120},
            "body": {"type": "string", "description": "Optional details, shown in the island's card."},
            "kind": {"type": "string", "enum": list(island.KINDS), "default": "info",
                     "description": "Sets the icon: info, done, question (you need input), warning, error."},
        },
        "required": ["title"],
        "additionalProperties": False,
    },
    "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False,
                    "openWorldHint": False},
}


def _result(id_: Any, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "result": result}


def _error(id_: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


def _call_tool(params: dict) -> dict:
    if params.get("name") != "notify":
        raise LookupError(f"unknown tool: {params.get('name')}")
    args = params.get("arguments") or {}
    try:
        where = island.send(str(args.get("title", "")), str(args.get("body", "") or ""),
                            str(args.get("kind", "info") or "info"))
    except island.NotifyError as exc:
        return {"content": [{"type": "text", "text": f"Not shown: {exc}"}], "isError": True}
    text = "Shown in the island." if where == "island" else \
        "The island is not running; shown as a desktop notification."
    return {"content": [{"type": "text", "text": text}], "isError": False}


def handle(message: dict) -> dict | None:
    """Answer one JSON-RPC message; None for notifications."""
    method = message.get("method")
    id_ = message.get("id")
    is_request = "id" in message
    params = message.get("params") or {}
    if not is_request:
        return None
    if method == "initialize":
        return _result(id_, {
            "protocolVersion": params.get("protocolVersion") or PROTOCOL,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "traykit", "title": "Traykit", "version": __version__},
            "instructions": "Use the notify tool to tell the user, in the top bar of their screen, "
                            "that a long task is done or that you need them.",
        })
    if method == "ping":
        return _result(id_, {})
    if method == "tools/list":
        return _result(id_, {"tools": [NOTIFY_TOOL]})
    if method == "tools/call":
        try:
            return _result(id_, _call_tool(params))
        except LookupError as exc:
            return _error(id_, -32602, str(exc))
    return _error(id_, -32601, f"method not found: {method}")


def serve(stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> int:
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            reply = _error(None, -32700, "parse error")
        else:
            if not isinstance(message, dict):
                reply = _error(None, -32600, "invalid request")
            else:
                reply = handle(message)
        if reply is not None:
            stdout.write(json.dumps(reply) + "\n")
            stdout.flush()
    return 0
