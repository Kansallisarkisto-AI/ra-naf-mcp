"""The meta-server: one MCP endpoint that forwards to other MCP servers, each under its own namespace.

It has no search logic and no data of its own. Everything it serves is listed in upstreams.json, one entry per server:

  namespace      required. Tool names are prefixed with it: namespace "ka" and the tool df_search give ka_df_search.
  url            required. The upstream's MCP address. It may contain ${NAME}, which is replaced by that environment variable (on
                 Hugging Face: a Space variable), so an address need not be written into the file.
  title, description   what list_sources tells the model about it, and the line it gets in the server instructions.
  enabled        false keeps the entry in the file but does not serve it. Default true.
  summary, collections, link   optional. Only for the page shown in a browser (home.py), not for the model.
  label          optional. Put in front of every one of this source's tool descriptions, e.g. "[Finland, Kansallisarkisto]", so the model
                 sees which archive a tool belongs to wherever it reads the tool list (server instructions are not shown by every client).
  tool_notes     optional. {upstream tool name: sentence} added to the end of that tool's description: use it to point to the other
                 archive's equivalent ("Finnish court records: ka_tuomiokirjat_search").
  include_tools  optional. Only these upstream tool names are shown (a curated subset keeps the tool list, which the model reads on
                 every turn, short).
  exclude_tools  optional. These upstream tool names are hidden.

Adding a server is one new entry in the file, with no code change. The upstream servers keep their own endpoints, so they can still be
used directly.
"""

import json
import os
from pathlib import Path

from fastmcp import FastMCP
from fastmcp.server import create_proxy
from fastmcp.server.middleware import Middleware, MiddlewareContext
from fastmcp.exceptions import ToolError

CONFIG = Path(__file__).with_name("upstreams.json")


def load_config(path: Path = CONFIG) -> list[dict]:
    entries = [e for e in json.loads(path.read_text(encoding="utf-8")) if e.get("enabled", True)]
    for e in entries:
        e["url"] = os.path.expandvars(e.get("url", ""))
        if "${" in e["url"] or "$" in e["url"]:
            raise ValueError(f"upstreams.json: the environment variable in {e['namespace']!r} url is not set: {e['url']}")
    for e in entries:
        missing = [k for k in ("namespace", "url") if not e.get(k)]
        if missing:
            raise ValueError(f"upstreams.json: an entry is missing {missing}: {e}")
    names = [e["namespace"] for e in entries]
    if len(names) != len(set(names)):
        raise ValueError(f"upstreams.json: namespaces must be unique, got {names}")
    return entries


class ToolFilter(Middleware):
    """Shows and allows only the tools each entry's include_tools / exclude_tools leave, and adds each source's label and tool notes to
    the descriptions. Applies to the namespaced names."""

    def __init__(self, entries: list[dict]):
        self.shown = {}
        self.labels = {}  # namespaced tool name prefix -> label
        self.notes = {}  # namespaced tool name -> note
        for e in entries:
            prefix = e["namespace"] + "_"
            if e.get("label"):
                self.labels[prefix] = e["label"]
            self.notes.update({prefix + tool: note for tool, note in e.get("tool_notes", {}).items()})
            self.shown[prefix] = (
                {prefix + t for t in e["include_tools"]} if e.get("include_tools") else None,
                {prefix + t for t in e.get("exclude_tools", [])},
            )

    def allowed(self, name: str) -> bool:
        for prefix, (include, exclude) in self.shown.items():
            if name.startswith(prefix):
                return name not in exclude and (include is None or name in include)
        return True  # the meta-server's own tools

    def described(self, tool):
        label = next((l for p, l in self.labels.items() if tool.name.startswith(p)), "")
        note = self.notes.get(tool.name, "")
        if not (label or note):
            return tool
        text = " ".join(part for part in (f"[{label}]" if label else "", (tool.description or "").strip(), note) if part)
        return tool.model_copy(update={"description": text})

    async def on_list_tools(self, context: MiddlewareContext, call_next):
        return [self.described(tool) for tool in await call_next(context) if self.allowed(tool.name)]

    async def on_call_tool(self, context: MiddlewareContext, call_next):
        if not self.allowed(context.message.name):
            raise ToolError(f"Unknown tool: {context.message.name}")
        return await call_next(context)


def build_server(entries: list[dict] | None = None, targets: dict | None = None) -> FastMCP:
    """The meta-server. `targets` maps a namespace to something other than its url (a FastMCP instance, in tests)."""
    entries = load_config() if entries is None else entries
    targets = targets or {}
    lines = "\n".join(f"- {e['title']} (tools start with {e['namespace']}_): {e.get('description', '')}" for e in entries)
    meta = FastMCP(
        name="RA-NAF",
        instructions=(
            "RA-NAF MCP: search of the Swedish National Archives (Riksarkivet, RA) and the National Archives of Finland (Kansallisarkisto, "
            "NAF) through one server. Finland belonged to the Swedish realm until 1809, so the two archives hold related material from "
            "the Middle Ages onwards: use both for research on that period, and tell the user which archive each result comes from.\n\n"
            "WHICH ARCHIVE TO SEARCH: if the user names neither archive, or names both countries, search BOTH and say what you searched in each; "
            "do not stop after one archive. Court records, for example, are in both: Finnish ones with ka_tuomiokirjat_search, Swedish ones "
            "with ra_search_transcribed.\n\n"
            "Each archive's tools start with its own prefix (ka_ for the Finnish archive, ra_ for the Swedish) and behave as that archive "
            "describes them. The two have DIFFERENT search syntax, languages, place-name conventions and link rules: for example, quoted "
            "phrases and | alternatives work on the Finnish side but quoted phrases return nothing on the Swedish transcribed text, and "
            "fuzzy matching is a parameter on one side and a ~ suffix on the other. Never apply one archive's rules to the other, and "
            "never build or edit a link for either. Call list_sources to see what is connected.\n\n"
            + lines
        ),
    )

    @meta.tool(name="list_sources", annotations={"title": "Connected archives", "readOnlyHint": True},
               description="List the two archives connected to this server (Riksarkivet and Kansallisarkisto): the prefix of their tools and what each holds.")
    def list_sources() -> str:
        return "\n".join(f"{e['namespace']}_*  {e['title']}: {e.get('description', '')}" for e in entries) or "No sources are connected."

    for e in entries:
        meta.mount(create_proxy(targets.get(e["namespace"], e["url"])), namespace=e["namespace"])
    meta.add_middleware(ToolFilter(entries))
    return meta