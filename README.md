# RA-NAF meta-MCP

An [MCP](https://modelcontextprotocol.io/) server that gives AI assistants one entry point to the **Swedish National Archives
(Riksarkivet, RA)** and the **National Archives of Finland (Kansallisarkisto, NAF)**. It forwards to the two archives' own MCP servers
and puts each archive's tools under its own prefix (`ra_`, `ka_`). It has no data or search logic of its own: one tool,
`list_sources`, plus the tools of the configured servers. The upstream servers keep running at their own addresses and can still be
connected directly.

## Use it

|  |  |
|---|---|
| **MCP address** | `https://kansallisarkisto-ra-naf-mcp.hf.space/ra-naf-mcp` (no trailing slash) |
| **Hugging Face Space** | https://huggingface.co/spaces/Kansallisarkisto/RA-NAF-MCP |
| **Transport** | streamable HTTP |

Add the address as a custom MCP connector (by URL) in an AI client such as Claude or Mistral Vibe. Opening the address' root in a
browser shows a page describing the sources.

## Data sources

- **Kansallisarkisto (Finland):** machine-transcribed records, searchable in full text. Diplomatarium Fennicum (medieval charters,
  859–1530), voudintilit (bailiff accounts, 1539–1635), tuomiokirjat (lower-court records, 1610–1931), perukirjat (estate
  inventories, 18th–20th century) and Orthodox church records (18th–20th century). Served by the
  Kansallisarkisto content-search (Sisältöhaku) MCP server.
- **Riksarkivet (Sweden):** the Swedish National Archives' own MCP server, with AI-transcribed court records, a catalogue of over two
  million records, medieval charters, church records and more:
  [Riksarkivet/ra-mcp on Hugging Face](https://huggingface.co/spaces/Riksarkivet/ra-mcp).

The texts are machine-recognised, so they contain errors; quotations and names should be checked against the archives' page images.

## Configure

Everything is in `upstreams.json`, one entry per server (the fields are described at the top of `meta.py`):

- `namespace`: tool prefix (`ka` + `df_search` = `ka_df_search`)
- `url`: the upstream's MCP address
- `title`, `description`: shown to the model (`list_sources` and the server instructions)
- `label`: put in front of each of that source's tool descriptions, e.g. `[Finland, Kansallisarkisto]`
- `tool_notes`: a sentence added to one tool's description, e.g. pointing to the other archive's equivalent
- `summary`, `collections`, `link`: shown on the page opened in a browser, not to the model
- `enabled`: `false` keeps the entry but does not serve it
- `include_tools` / `exclude_tools`: show a subset of an upstream's tools. The model reads every tool description on every turn, so a
  short list helps

**To add a server:** add an entry and restart. No code changes.

## Run locally

    pip install -r requirements.txt
    python main.py            # http://localhost:7860/ra-naf-mcp   (PORT and MCP_PATH override)
    pytest tests

`/health` answers at the root. Check a running server with `python scripts/check_space.py <address>`, which lists the tools per
source.

## Logging and privacy

One JSON line per MCP request goes to standard output (`usage_log.py`): time, event, tool name, client name and version, user agent,
a hashed session id, session age, status, duration and response size. It does **not** log search terms or other arguments, IP addresses
or response content, and only a fixed list of fields can be logged. `USAGE_LOG=0` turns it off.

The meta-server passes search terms on to the upstream servers, so each upstream's own logging and privacy rules apply to them.

## License

Apache License 2.0, see [LICENSE](LICENSE).