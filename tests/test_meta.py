import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from fastmcp import Client, FastMCP

from meta import build_server, load_config


def upstream(name: str) -> FastMCP:
    s = FastMCP(name)

    @s.tool
    def search(keyword: str) -> str:
        return f"{name} found {keyword}"

    @s.tool
    def secret() -> str:
        return "hidden"

    return s


ENTRIES = [
    {"namespace": "a", "title": "Alpha", "description": "first", "url": "unused"},
    {"namespace": "b", "title": "Beta", "description": "second", "url": "unused", "include_tools": ["search"]},
]
TARGETS = {"a": upstream("a"), "b": upstream("b")}


async def names(entries=ENTRIES):
    async with Client(build_server(entries, TARGETS)) as c:
        return {t.name for t in await c.list_tools()}


def test_tools_are_namespaced_and_filtered():
    assert asyncio.run(names()) == {"list_sources", "a_search", "a_secret", "b_search"}  # b's include_tools hides b_secret


def test_exclude_tools():
    entries = [{**ENTRIES[0], "exclude_tools": ["secret"]}]
    assert asyncio.run(names(entries)) == {"list_sources", "a_search"}


def test_calls_are_forwarded_and_hidden_tools_refused():
    async def go():
        async with Client(build_server(ENTRIES, TARGETS)) as c:
            assert "b found x" in (await c.call_tool("b_search", {"keyword": "x"})).content[0].text
            with pytest.raises(Exception):
                await c.call_tool("b_secret", {})
            assert "Alpha" in (await c.call_tool("list_sources", {})).content[0].text
    asyncio.run(go())


def test_config_checks(tmp_path):
    f = tmp_path / "u.json"
    f.write_text('[{"namespace":"x","url":"u"},{"namespace":"x","url":"v"}]')
    with pytest.raises(ValueError):
        load_config(f)
    f.write_text('[{"namespace":"x"}]')
    with pytest.raises(ValueError):
        load_config(f)
    f.write_text('[{"namespace":"x","url":"u","enabled":false}]')
    assert load_config(f) == []


def test_url_comes_from_the_environment(tmp_path, monkeypatch):
    f = tmp_path / "u.json"
    f.write_text('[{"namespace":"x","url":"${SOME_URL}"}]')
    with pytest.raises(ValueError):
        load_config(f)
    monkeypatch.setenv("SOME_URL", "https://example.org/mcp/")
    assert load_config(f)[0]["url"] == "https://example.org/mcp/"


def test_shipped_config_loads():
    assert [e["namespace"] for e in load_config()] == ["ka", "ra"]


def test_label_and_note_are_added_to_descriptions():
    entries = [{**ENTRIES[0], "label": "Alphaland", "tool_notes": {"search": "See b_search for the other archive."}}, ENTRIES[1]]

    async def go():
        async with Client(build_server(entries, TARGETS)) as c:
            return {t.name: t.description for t in await c.list_tools()}

    d = asyncio.run(go())
    assert d["a_search"].startswith("[Alphaland] ") and d["a_search"].endswith("See b_search for the other archive.")
    assert not (d["b_search"] or "").startswith("[")  # no label for b
    assert "[Alphaland]" in d["a_secret"] and "See b_search" not in d["a_secret"]  # the note is for one tool only


def test_home_page_lists_sources_and_escapes():
    from home import render_home

    entries = [
        {"namespace": "k", "title": "Kansallis <b>", "summary": "S", "collections": [{"name": "Tuomiokirjat", "period": "1610–1931", "text": "T"}]},
        {"namespace": "r", "title": "Riks", "link": {"text": "RA", "url": "https://huggingface.co/spaces/Riksarkivet/ra-mcp"}},
        {"namespace": "x", "title": "Bad", "link": {"text": "no", "url": "javascript:alert(1)"}},
    ]
    page = render_home(entries, "https://h.example/ra-naf-mcp")
    assert "Tuomiokirjat" in page and "1610–1931" in page and "https://h.example/ra-naf-mcp" in page
    assert "Kansallis &lt;b&gt;" in page and "<b>" not in page.split("<main>")[1].split("Kansallis")[1][:10]
    assert 'href="https://huggingface.co/spaces/Riksarkivet/ra-mcp"' in page
    assert 'target="_blank"' in page  # the Space shows this page in a frame, and huggingface.co refuses to load inside one
    assert "javascript:" not in page  # only https links are rendered
    assert 'href="https://github.com/Kansallisarkisto-AI/ra-naf-mcp" target="_blank"' in page  # the code link, at the end