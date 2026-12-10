"""The usage log: what it writes, and above all what it never writes."""

import json
import time

from starlette.applications import Starlette
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

import usage_log
from usage_log import Pseudonymizer, UsageLogMiddleware

FIELDS = {"type", "ts", "event", "tool", "client", "protocol", "ua", "session", "age_s", "status", "ms", "resp_bytes", "total", "returned", "found", "outcome", "error"}
INITIALIZE = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "clientInfo": {"name": "claude-ai", "version": "0.1.0"}}}
SESSION = {"mcp-session-id": "raw-session-id-123"}


def call(tool, **arguments):
    return {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}


def make_app(received=None, extra=None):
    async def mcp(request):
        body = await request.body()
        if received is not None:
            received.append(body)
        if extra:
            request.scope["usage_extra"] = dict(extra)  # what annotate() does inside a real MCP request
        try:
            method = json.loads(body).get("method")
        except Exception:
            method = None
        return JSONResponse({"jsonrpc": "2.0", "id": 1, "result": {}}, headers=SESSION if method == "initialize" else {})

    async def health(request):
        return PlainTextResponse("ok")

    return Starlette(routes=[Route("/mcp/", mcp, methods=["POST", "GET"]), Route("/health", health)])


def make(received=None, extra=None, **options):
    middleware = UsageLogMiddleware(make_app(received, extra), pseudonymize=Pseudonymizer("test-secret"), **options)
    return TestClient(middleware), middleware


def lines(capsys) -> list[dict]:
    return [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]


def test_a_line_has_only_the_allowed_fields_and_the_ones_you_expect(capsys):
    client, _ = make(extra={"total": 0, "returned": 0, "outcome": "ok"})
    client.post("/mcp/", json=INITIALIZE, headers={"user-agent": "Claude-User"})
    client.post("/mcp/", json=call("df_search", keyword="lepros*"), headers=SESSION)
    first, second = lines(capsys)
    assert set(first) | set(second) <= FIELDS
    assert first["event"] == "initialize" and first["client"] == "claude-ai 0.1.0" and first["protocol"] == "2025-06-18" and first["age_s"] == 0 and first["ua"] == "Claude-User"
    assert second["event"] == "tools/call" and second["tool"] == "df_search" and second["client"] == "claude-ai 0.1.0" and second["session"] == first["session"]
    assert second["status"] == 200 and second["ms"] >= 0 and (second["total"], second["returned"], second["outcome"]) == (0, 0, "ok")


def test_arguments_are_never_written_not_even_cleaned(capsys):
    client, _ = make()
    client.post("/mcp/", json=call("tuomiokirjat_search", keyword="Matti Meikäläinen 010170-123A anna.virtanen@example.org", research_context="family history of Meikäläinen", hidden="ullakkolauta"), headers=SESSION)
    output = capsys.readouterr().out
    for secret in ("Matti", "Meikäläinen", "010170", "anna.virtanen", "ullakkolauta", "family history"):
        assert secret not in output, secret
    assert '"args"' not in output and "keyword" not in output


def test_no_address_no_raw_session_id_and_no_visitor_are_written(capsys):
    client, _ = make()
    client.post("/mcp/", json=INITIALIZE, headers={"x-forwarded-for": "203.0.113.9", "x-real-ip": "203.0.113.9"})
    client.post("/mcp/", json=call("df_search", keyword="x"), headers={**SESSION, "x-forwarded-for": "203.0.113.9"})
    output = capsys.readouterr().out
    assert "203.0.113.9" not in output and "raw-session-id-123" not in output and "visitor" not in output
    assert all(len(event["session"]) == 12 for event in map(json.loads, output.splitlines()))


def test_the_age_of_a_session_is_counted_from_its_initialize(capsys):
    client, middleware = make()
    client.post("/mcp/", json=INITIALIZE)
    client_name, _ = middleware.sessions["raw-session-id-123"]
    middleware.sessions["raw-session-id-123"] = (client_name, time.monotonic() - 90)  # pretend the session started 90 seconds ago
    client.post("/mcp/", json=call("df_search", keyword="x"), headers=SESSION)
    client.post("/mcp/", json=call("df_search", keyword="x"), headers={"mcp-session-id": "a-session-from-before-a-restart"})
    _, known, unknown = lines(capsys)
    assert 89 <= known["age_s"] <= 92
    assert "age_s" not in unknown and unknown["client"] == "unknown"  # a session this process never saw: no age, no client


def test_names_that_are_not_plain_are_replaced_and_the_user_agent_is_cleaned(capsys):
    client, _ = make()
    odd_init = {**INITIALIZE, "params": {"clientInfo": {"name": "Matti's laptop; 010170-123A", "version": "1"}, "protocolVersion": "weird version!"}}
    client.post("/mcp/", json=odd_init, headers={"user-agent": "agent\x00\x1b[31m" + "x" * 300})
    client.post("/mcp/", json=call("find Matti 010170-123A"), headers=SESSION)
    client.post("/mcp/", json={"jsonrpc": "2.0", "id": 5, "method": "x" * 200})
    first, second, third = lines(capsys)
    assert first["client"] == "unknown" and first["protocol"] == "unknown"
    assert "\x00" not in first["ua"] and "\x1b" not in first["ua"] and len(first["ua"]) <= 120
    assert second["tool"] == "other" and third["event"] == "other"
    assert "Matti" not in json.dumps([first, second, third])


def test_a_tool_can_only_add_the_allowed_fields_of_the_right_kind(capsys):
    extra = {"total": 12, "returned": 10, "found": False, "outcome": "failed", "error": "KeyError", "keyword": "Matti", "text": "Matti 010170-123A"}
    make(extra=extra)[0].post("/mcp/", json=call("df_search", keyword="x"), headers=SESSION)
    line = lines(capsys)[0]
    assert (line["total"], line["returned"], line["found"], line["outcome"], line["error"]) == (12, 10, False, "failed", "KeyError")
    assert "keyword" not in line and "text" not in line
    bad = {"total": True, "returned": "10", "found": 1, "outcome": "ok; and Matti 010170-123A", "error": "x" * 100}
    make(extra=bad)[0].post("/mcp/", json=call("df_search", keyword="x"), headers=SESSION)
    assert set(lines(capsys)[0]) & {"total", "returned", "found", "outcome", "error"} == set()  # wrong kinds and free text are dropped


def test_the_application_receives_the_request_unchanged(capsys):
    received = []
    body = call("df_search", keyword="a" * 300)
    make(received)[0].post("/mcp/", json=body)
    assert json.loads(received[0]) == body


def test_only_mcp_posts_that_say_something_are_logged(capsys):
    client, _ = make()
    client.get("/health")
    client.get("/mcp/")
    client.post("/mcp/", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    client.post("/mcp/", json={"jsonrpc": "2.0", "id": 3, "method": "ping"})
    client.post("/mcp/", content=b"this is not json")
    assert lines(capsys) == []  # and none of those requests failed (the test client raises on a server error)


def test_a_batch_is_logged_one_line_per_message(capsys):
    make()[0].post("/mcp/", json=[call("df_search", keyword="a"), {"jsonrpc": "2.0", "id": 4, "method": "tools/list"}])
    assert [(e["event"], e.get("tool")) for e in lines(capsys)] == [("tools/call", "df_search"), ("tools/list", None)]


def test_a_session_hash_is_stable_and_depends_on_the_secret():
    first = Pseudonymizer("secret")
    assert first("abc") == first("abc") and first("abc") != first("abd") and Pseudonymizer("other")("abc") != first("abc")


def test_it_can_be_switched_off(capsys, monkeypatch):
    monkeypatch.setenv("USAGE_LOG", "0")
    make()[0].post("/mcp/", json=call("df_search", keyword="x"))
    assert lines(capsys) == []


def test_a_broken_log_never_breaks_the_request(capsys, monkeypatch):
    client, _ = make()
    monkeypatch.setattr(UsageLogMiddleware, "_write", lambda self, event: (_ for _ in ()).throw(OSError("disk full")))
    assert client.post("/mcp/", json=call("df_search", keyword="x")).status_code == 200


def test_annotate_does_nothing_outside_a_request():
    usage_log.annotate(total=1)


def test_response_size_is_logged_for_a_single_call(tmp_path):
    import io
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Route
    from starlette.testclient import TestClient

    async def endpoint(request):
        return JSONResponse({"jsonrpc": "2.0", "id": 1, "result": {"text": "x" * 500}})

    stream = io.StringIO()
    app = UsageLogMiddleware(Starlette(routes=[Route("/mcp/", endpoint, methods=["POST"])]), path_prefix="/mcp/", stream=stream)
    client = TestClient(app)
    client.post("/mcp/", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    client.post("/mcp/", json=[{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}])
    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert lines[0]["resp_bytes"] > 500
    assert all("resp_bytes" not in line for line in lines[1:])  # a batch cannot be split between its calls