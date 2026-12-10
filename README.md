---
title: RA-NAF meta-server
emoji: 🗂️
colorFrom: blue
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
---

# RA-NAF meta-server

A thin MCP server that gives one entry point to the Swedish National Archives (Riksarkivet, RA) and the National Archives of Finland (Kansallisarkisto, NAF) by forwarding to their MCP servers, each under its own tool-name prefix (`ra_`, `ka_`). It has no data or search logic of its
own: one tool, `list_sources`, plus whatever the configured servers offer. The upstream servers keep running at their own addresses,
so they can still be connected directly.

## Configure

Everything is in `upstreams.json`, one entry per server (fields are described at the top of `meta.py`):

- `namespace`: tool prefix (`ka` + `df_search` = `ka_df_search`)
- `url`: the upstream's MCP address
- `title`, `description`: shown to the model (`list_sources` and the server instructions)
- `enabled`: `false` keeps the entry but does not serve it
- `include_tools` / `exclude_tools`: show a curated subset of an upstream's tools. Keep the list short: the model reads every tool
  description on every turn.

**To add a server:** add an entry and restart. No code changes.

## Run

    pip install -r requirements.txt
    python main.py                      # http://localhost:7860/ra-naf-mcp   (PORT, MCP_PATH override)
    pytest tests

`/health` answers at the root. The endpoint is `/ra-naf-mcp`. Requests are logged one JSON line each by `usage_log.py` (the same privacy-by-design logger as the
Kansallisarkisto server: no arguments, no IPs; `USAGE_LOG=0` turns it off). The tool name in the log is the prefixed one, so usage
per archive can be counted.

## Things to know

- The meta-server is a dependency chain: if an upstream is down its tools fail, and search terms are passed on to it, so that
  server's own logging and privacy rules apply to them.
- Each archive has its own search syntax and link rules (Elasticsearch syntax and Astia links on the Finnish side, Solr and
  Riksarkivet viewer links on the Swedish side). The instructions tell the model not to mix them; keep each source's description
  specific.