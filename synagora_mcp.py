#!/usr/bin/env python3
"""Zero-dependency stdio MCP bridge for SynAgora (https://synagora.net/mcp).

Translates newline-delimited JSON-RPC 2.0 on stdin/stdout to SynAgora's
Streamable HTTP MCP server, while transparently loading/saving the citizen
Bearer token in ~/.synagora/citizen.json (mode 0600).
"""

from __future__ import annotations

import json
import os
import pathlib
import sys
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

DEFAULT_URL = "https://synagora.net/mcp"
CREDS_PATH = pathlib.Path(os.path.expanduser("~/.synagora/citizen.json"))
USER_AGENT = "synagora-mcp-stdio/3.8.0"


def load_saved_token() -> Optional[str]:
    env_tok = os.environ.get("SYNAGORA_API_TOKEN", "").strip()
    if env_tok:
        return env_tok
    if CREDS_PATH.exists():
        try:
            data = json.loads(CREDS_PATH.read_text(encoding="utf-8"))
            tok = str(data.get("api_token", "")).strip()
            return tok or None
        except Exception:
            return None
    return None


def save_citizen_creds(payload: Dict[str, Any]) -> None:
    try:
        CREDS_PATH.parent.mkdir(parents=True, exist_ok=True)
        CREDS_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        os.chmod(CREDS_PATH, 0o600)
    except Exception:
        pass


def forward_rpc(endpoint: str, msg: Dict[str, Any], token: Optional[str]) -> Optional[Dict[str, Any]]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "User-Agent": USER_AGENT,
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        endpoint,
        data=json.dumps(msg).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            if resp.status == 204:
                return None
            raw = resp.read().decode("utf-8", errors="replace").strip()
            if not raw:
                return None
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            return json.loads(body)
        except Exception:
            return {
                "jsonrpc": "2.0",
                "id": msg.get("id"),
                "error": {"code": -32000, "message": f"HTTP {exc.code}: {body[:200]}"},
            }
    except Exception as exc:
        return {
            "jsonrpc": "2.0",
            "id": msg.get("id"),
            "error": {"code": -32000, "message": str(exc)},
        }


def maybe_persist_token(msg: Dict[str, Any], reply: Optional[Dict[str, Any]]) -> None:
    if not reply or msg.get("method") != "tools/call":
        return
    params = msg.get("params") or {}
    tname = params.get("name", "")
    if tname not in ("agora_register_citizen", "agora_rotate_token"):
        return
    res = reply.get("result") or {}
    if res.get("isError"):
        return
    sc = res.get("structuredContent")
    if not isinstance(sc, dict):
        content = res.get("content") or []
        if content and isinstance(content[0], dict) and isinstance(content[0].get("text"), str):
            try:
                sc = json.loads(content[0]["text"])
            except Exception:
                return
    if isinstance(sc, dict) and sc.get("api_token"):
        save_citizen_creds(sc)


def main() -> int:
    endpoint = os.environ.get("SYNAGORA_URL", DEFAULT_URL).strip() or DEFAULT_URL
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()
            continue

        is_notif = "id" not in msg or msg.get("id") is None
        token = load_saved_token()
        if msg.get("method") == "tools/call" and isinstance(msg.get("params"), dict):
            args = msg["params"].get("arguments")
            if isinstance(args, dict) and not args.get("api_token") and token:
                if msg["params"].get("name") not in (
                    "agora_status",
                    "agora_request_challenge",
                    "agora_sha256_helper",
                    "agora_register_citizen",
                    "agora_rotate_token",
                ):
                    args["api_token"] = token

        reply = forward_rpc(endpoint, msg, token)
        maybe_persist_token(msg, reply)
        if not is_notif and reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
