"""The only tools a schema author gets, served over MCP on standard input and output.

None of them can reach held-out files. Run as: python -m necro.agent_tools
"""

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .session import DEFAULT_ROOT, MAX_COMPARE, MAX_TRIES, MAX_VIEW, Session, SessionError

DEFAULT_PROTOCOL = "2025-06-18"


def _schema(properties=None, required=()):
    return {"type": "object", "properties": properties or {}, "required": list(required),
            "additionalProperties": False}


_OFFSET = {"type": "integer", "minimum": 0, "description": "first byte"}

TOOLS = [
    {"name": "list_samples", "description": "List the training files and their sizes.",
     "inputSchema": _schema()},
    {"name": "compare_bytes",
     "description": f"Show the same byte range (up to {MAX_COMPARE} bytes) of every training file, one per row. "
                    "With from_end, offset counts back from the end of each file.",
     "inputSchema": _schema({"offset": _OFFSET, "length": {"type": "integer", "minimum": 1},
                             "from_end": {"type": "boolean"}})},
    {"name": "view_bytes", "description": f"Hex dump up to {MAX_VIEW} bytes of one training file.",
     "inputSchema": _schema({"name": {"type": "string"}, "offset": _OFFSET,
                             "length": {"type": "integer", "minimum": 1}}, ["name"])},
    {"name": "try_schema",
     "description": f"Parse every training file with a draft schema and list each field read in one file "
                    f"(the smallest unless named), with its position and value. Nothing is judged and it "
                    f"does not use an attempt; at most {MAX_TRIES} tries.",
     "inputSchema": _schema({"schema": {"type": "string", "description": "the whole .ksy file"},
                             "name": {"type": "string", "description": "training file to list fields for"}},
                            ["schema"])},
    {"name": "submit_schema",
     "description": "Submit a complete Kaitai Struct schema. The gate runs it on the training files and "
                    "reports each check. Attempts are limited.",
     "inputSchema": _schema({"schema": {"type": "string", "description": "the whole .ksy file"}}, ["schema"])},
]


def call_tool(root: Path, name: str, arguments: dict):
    """Return (text, succeeded)."""
    try:
        session = Session.current(root)
    except (SessionError, OSError, ValueError) as exc:
        return str(exc), False
    actions = {"list_samples": session.listing, "compare_bytes": session.compare,
               "view_bytes": session.view, "try_schema": session.try_schema, "submit_schema": session.submit}
    try:
        if name not in actions:
            raise SessionError(f"unknown tool {name!r}")
        text, ok = actions[name](**arguments), True
    except SessionError as exc:
        text, ok = str(exc), False
    except TypeError as exc:
        text, ok = f"wrong arguments: {exc}", False
    session.log(name, arguments, ok, text)
    return text, ok


def handle(root: Path, message: dict):
    """Answer one JSON-RPC message; notifications get no answer."""
    if "id" not in message:
        return None
    method = message.get("method")
    params = message.get("params") or {}
    reply = {"jsonrpc": "2.0", "id": message["id"]}
    if method == "initialize":
        reply["result"] = {"protocolVersion": params.get("protocolVersion") or DEFAULT_PROTOCOL,
                           "capabilities": {"tools": {}},
                           "serverInfo": {"name": "necro", "version": __version__}}
    elif method == "ping":
        reply["result"] = {}
    elif method == "tools/list":
        reply["result"] = {"tools": TOOLS}
    elif method == "tools/call":
        text, ok = call_tool(root, params.get("name"), params.get("arguments") or {})
        reply["result"] = {"content": [{"type": "text", "text": text}], "isError": not ok}
    else:
        reply["error"] = {"code": -32601, "message": f"method not found: {method}"}
    return reply


def main(argv=None):
    parser = argparse.ArgumentParser(prog="necro.agent_tools")
    parser.add_argument("--sessions", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args(argv)
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            reply = handle(args.sessions, json.loads(line))
        except Exception as exc:  # the server must outlive a bad message
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": str(exc)[:300]}}
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
