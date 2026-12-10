"""Usage log: one JSON line per MCP request on stdout, with nothing in it that identifies a person or reveals what was asked.

It is written for a server with no sign-in. Every field is on an allowlist (below), and the arguments of a tool call, such as the search
terms, are never copied, so they cannot end up in a log by mistake. It is a pure ASGI middleware that knows nothing about FastMCP, so
the same file works in front of any MCP server that exposes an ASGI app.

A line:
  {"type":"usage","ts":"2026-10-14T09:12:03Z","event":"tools/call","tool":"df_search","client":"claude-ai 0.1.0","ua":"Claude-User",
   "session":"b4e828f2f0b9","age_s":41,"status":200,"ms":182,"total":0,"returned":0,"outcome":"ok"}

  ts       when the request finished (UTC)
  event    the MCP method: initialize, tools/list or tools/call
  tool     the tool called (only a plain tool name is written)
  client   the client's own name and version, taken from its initialize message
  ua       the User-Agent header, cut to 120 characters
  session  a keyed hash of the MCP session id; the id itself is never written, because it works as a credential while the session lives
  age_s    seconds since that session's initialize: the length of a session is the largest age_s among its lines
  status   the HTTP status
  ms       how long the request took
  resp_bytes  the size of the response body in bytes, as sent (JSON-encoded, so non-ASCII text counts for more than its characters:
           an upper estimate). Roughly resp_bytes / 4 tokens for English and resp_bytes / 3 for old Swedish or Finnish. For tools/list it
           is the fixed cost every turn of a conversation pays for the tool descriptions; for tools/call, what that result adds to the
           conversation. Left out when one request carries several calls, because the size cannot be split between them.
  and what a tool reports about itself through annotate(): total, returned, found, outcome, error

Not logged, on purpose: IP addresses (not even hashed), arguments, and anything from the response.
This says what the logger writes; whether that is enough for your purposes (retention, a privacy notice) is for you and your data protection officer.

Settings (environment variables): USAGE_LOG=0 turns it off. USAGE_SALT is the secret for the session hash; if it is not set a random one
is made at each start, so set it to keep the hash of a session the same across restarts.
"""

import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import time
from collections import OrderedDict
from datetime import datetime, timezone

MAX_BODY = 1_000_000  # larger request bodies are passed on untouched and not logged
SESSIONS_KEPT = 5_000  # sessions remembered, to tell which client a later call belongs to and how old the session is
SKIP = ("notifications/", "ping")  # protocol chatter that says nothing about use

# What a tool may add to its line with annotate(). Anything else it reports is dropped, so a mistake in a tool cannot log a search term.
ANNOTATIONS = {"total": int, "returned": int, "found": bool, "outcome": str, "error": str}

_METHOD = re.compile(r"[\w./-]{1,64}")  # an MCP method, such as tools/call
_NAME = re.compile(r"[\w.-]{1,64}")  # a tool name
_LABEL = re.compile(r"[\w .+/-]{1,60}")  # a client name and version
_WORD = re.compile(r"[A-Za-z0-9_.-]{1,40}")  # an outcome or an error class


def plain(value, pattern: re.Pattern, fallback: str) -> str:
    """The value if it is a short plain string of the expected kind; otherwise the fallback."""
    return value if isinstance(value, str) and pattern.fullmatch(value) else fallback


class Pseudonymizer:
    """A short keyed hash: the same value gives the same result, and the value cannot be recovered from it without the secret."""

    def __init__(self, secret: str | None = None):
        self._key = (secret or os.getenv("USAGE_SALT") or secrets.token_hex(16)).encode()

    def __call__(self, value: str) -> str:
        return hmac.new(self._key, value.encode(), hashlib.sha256).hexdigest()[:12]


def annotate(**fields) -> None:
    """Add fields to the usage line of the MCP request being handled, for example how many hits a search found.
    Only the names in ANNOTATIONS are kept. Does nothing outside such a request, so tools can call it freely."""
    try:
        from fastmcp.server.dependencies import get_http_request

        get_http_request().scope.setdefault("usage_extra", {}).update(fields)
    except Exception:
        pass


def allowed(extra: dict) -> dict:
    """The annotations that are on the allowlist, with the right type and a plain value."""
    kept = {}
    for name, kind in ANNOTATIONS.items():
        value = extra.get(name)
        if kind is bool and isinstance(value, bool):
            kept[name] = value
        elif kind is int and isinstance(value, int) and not isinstance(value, bool):
            kept[name] = value
        elif kind is str and isinstance(value, str) and _WORD.fullmatch(value):
            kept[name] = value
    return kept


class UsageLogMiddleware:
    def __init__(self, app, path_prefix: str = "/mcp", enabled: bool | None = None, stream=None, pseudonymize=None):
        self.app = app
        self.prefix = "/" + path_prefix.strip("/")
        self.enabled = enabled if enabled is not None else os.getenv("USAGE_LOG", "1") != "0"
        self.stream = stream
        self.pseudonym = pseudonymize or Pseudonymizer()
        self.sessions: OrderedDict[str, tuple[str, float]] = OrderedDict()  # raw session id -> (client, when it started)

    async def __call__(self, scope, receive, send):
        if not (self.enabled and scope["type"] == "http" and scope["method"] == "POST" and scope["path"].startswith(self.prefix)):
            return await self.app(scope, receive, send)

        started = time.perf_counter()
        messages = await self._buffer(receive)
        queue = list(messages)

        async def replay():  # the application receives exactly what was sent
            return queue.pop(0) if queue else await receive()

        seen = {"status": None, "session": None, "bytes": 0}

        async def watch(message):
            if message["type"] == "http.response.start":
                seen["status"] = message["status"]
                for name, value in message.get("headers", []):
                    if name.lower() == b"mcp-session-id":
                        seen["session"] = value.decode("latin-1")
            elif message["type"] == "http.response.body":
                seen["bytes"] += len(message.get("body", b""))
            await send(message)

        try:
            await self.app(scope, replay, watch)
        except Exception:
            seen["status"] = 500
            raise
        finally:
            try:
                self._log(scope, messages, seen, round((time.perf_counter() - started) * 1000))
            except Exception:
                pass  # logging must never break a request

    async def _buffer(self, receive) -> list[dict]:
        messages, more = [], True
        while more:
            message = await receive()
            messages.append(message)
            more = message["type"] == "http.request" and message.get("more_body", False)
        return messages

    def _log(self, scope, messages, seen, ms) -> None:
        body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.request")
        if len(body) > MAX_BODY:
            return
        try:
            data = json.loads(body)
        except Exception:
            return
        calls = [m for m in (data if isinstance(data, list) else [data]) if isinstance(m, dict) and isinstance(m.get("method"), str) and not m["method"].startswith(SKIP)]
        if not calls:
            return
        headers = {name.decode("latin-1"): value.decode("latin-1") for name, value in scope.get("headers", [])}
        raw_session = headers.get("mcp-session-id") or seen["session"]
        extra = allowed(scope.get("usage_extra") or {})
        reported = False
        for call in calls:
            method = plain(call["method"], _METHOD, "other")
            params = call.get("params") if isinstance(call.get("params"), dict) else {}
            event = {"type": "usage", "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "event": method}
            if method == "tools/call":
                event["tool"] = plain(params.get("name"), _NAME, "other")
            if method == "initialize":
                info = params.get("clientInfo") if isinstance(params.get("clientInfo"), dict) else {}
                client = plain(" ".join(str(info.get(key, "")) for key in ("name", "version")).strip(), _LABEL, "unknown")
                if seen["session"]:
                    self._remember(seen["session"], client)
                event.update(client=client, protocol=plain(params.get("protocolVersion"), _WORD, "unknown"))
                age = 0 if raw_session else None
            else:
                client, started = self.sessions.get(raw_session or "", ("unknown", None))
                event["client"] = client
                age = round(time.monotonic() - started) if started is not None else None
            event["ua"] = "".join(ch for ch in headers.get("user-agent", "")[:120] if ch.isprintable())
            event["session"] = self.pseudonym(raw_session) if raw_session else None
            if age is not None:
                event["age_s"] = age
            event.update(status=seen["status"], ms=ms)
            if len(calls) == 1:
                event["resp_bytes"] = seen["bytes"]
            if method == "tools/call" and not reported:
                event.update(extra)  # what the tool reported about its own result: the first tool call of the request
                reported = True
            self._write(event)

    def _remember(self, session: str, client: str) -> None:
        self.sessions[session] = (client, time.monotonic())
        self.sessions.move_to_end(session)
        while len(self.sessions) > SESSIONS_KEPT:
            self.sessions.popitem(last=False)

    def _write(self, event: dict) -> None:
        stream = self.stream or sys.stdout
        stream.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
        stream.flush()