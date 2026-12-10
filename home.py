"""The page shown when the server's address is opened in a browser (the Space's App tab). Built from upstreams.json, so a new
source appears here when it is added there: give it a `summary`, optionally `collections` ({name, period, text}) and a `link` ({text, url})."""
 
import html

REPO_URL = "https://github.com/Kansallisarkisto-AI/ra-naf-mcp"
 
CSS = """
:root{--bg:#fbfaf7;--fg:#1d2024;--muted:#5d646d;--line:#dcd8cf;--card:#fff;--accent:#1f4e79;--code:#efece5}
@media (prefers-color-scheme:dark){:root{--bg:#14171a;--fg:#e8e6e1;--muted:#a2a8b0;--line:#2c3238;--card:#1b1f23;--accent:#8ab4e0;--code:#242a30}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:17px/1.6 Georgia,'Times New Roman',serif}
main{max-width:46rem;margin:0 auto;padding:3rem 1.25rem 4rem}
h1{font-size:2.1rem;line-height:1.2;margin:0 0 .5rem;letter-spacing:-.01em}
h2{font-size:1.25rem;margin:2.5rem 0 .75rem}
h3{font-size:1.05rem;margin:0 0 .25rem}
p{margin:.5rem 0}
.lead{font-size:1.15rem;color:var(--muted)}
a{color:var(--accent)}
.sans,code,button{font-family:system-ui,-apple-system,'Segoe UI',sans-serif}
.connect{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:1rem 1.1rem;margin:1.75rem 0}
.connect label{display:block;font:600 .8rem system-ui,sans-serif;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);margin-bottom:.4rem}
.addr{display:flex;gap:.6rem;align-items:center;flex-wrap:wrap}
code{background:var(--code);padding:.35rem .6rem;border-radius:6px;font-size:.95rem;word-break:break-all}
button{font-size:.85rem;border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:6px;padding:.35rem .7rem;cursor:pointer}
button:hover{border-color:var(--accent)}
.source{border-top:1px solid var(--line);padding:1.1rem 0}
.source:first-of-type{border-top:0}
.tag{font:600 .75rem system-ui,sans-serif;color:var(--accent);margin-left:.4rem}
.coll{list-style:none;padding:0;margin:.75rem 0 0}
.coll li{padding:.5rem 0;border-top:1px dotted var(--line);display:grid;grid-template-columns:11rem 1fr;gap:.2rem 1rem}
.coll li:first-child{border-top:0}
.coll .n{font-weight:600}
.coll .p{color:var(--muted);font:.85rem system-ui,sans-serif}
@media (max-width:34rem){.coll li{grid-template-columns:1fr}}
.note{border-left:3px solid var(--accent);padding:.1rem 0 .1rem .9rem;color:var(--muted);margin-top:2.5rem}
footer{margin-top:3rem;color:var(--muted);font:.85rem system-ui,sans-serif}
"""
 
 
def _source(entry: dict) -> str:
    e = html.escape
    parts = [f'<section class="source"><h3>{e(entry["title"])}<span class="tag">tools start with {e(entry["namespace"])}_</span></h3>']
    if entry.get("summary"):
        parts.append(f"<p>{e(entry['summary'])}</p>")
    if entry.get("collections"):
        rows = "".join(
            f'<li><span class="n">{e(c["name"])}<br><span class="p">{e(c.get("period", ""))}</span></span><span>{e(c.get("text", ""))}</span></li>'
            for c in entry["collections"]
        )
        parts.append(f'<ul class="coll">{rows}</ul>')
    link = entry.get("link")
    if link and str(link.get("url", "")).startswith("https://"):
        parts.append(f'<p><a href="{e(link["url"], quote=True)}" target="_blank" rel="noopener noreferrer">{e(link.get("text", link["url"]))}</a> ↗</p>')
    parts.append("</section>")
    return "".join(parts)


def render_home(entries: list[dict], endpoint: str) -> str:
    e = html.escape
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RA-NAF MCP: Swedish and Finnish National Archives MCP search</title><style>{CSS}</style></head>
<body><main>
<h1>RA-NAF MCP</h1>
<p class="lead">One MCP address combining the Swedish National Archives (Riksarkivet) and the National Archives of Finland (Kansallisarkisto) MCP servers.</p>
<p>Ask your AI assistant a question, and it can search available collections from both archives and compare what they hold.</p>

<div class="connect"><label>MCP address</label>
<div class="addr"><code id="addr">{e(endpoint)}</code><button type="button" id="copy">Copy</button></div>
<p class="sans" style="font-size:.9rem;color:var(--muted);margin-top:.7rem">Add the address as a custom MCP connector
(by URL) in an AI client such as Claude or Mistral Vibe.</p></div>

<h2>Data sources</h2>
{"".join(_source(x) for x in entries)}

<p class="note">The texts are machine-recognised (handwriting and print recognition), so they contain errors. Check quotations and names
against the archive's own page images before relying on them.</p>
<footer><p>The two archives work differently: search syntax, languages and link rules are each archive's own.</p>
<p>Source code and documentation: <a href="{e(REPO_URL, quote=True)}" target="_blank" rel="noopener noreferrer">{e(REPO_URL.removeprefix("https://"))}</a> ↗ (Apache-2.0)</p></footer>
</main>
<script>
document.getElementById('copy').onclick=function(){{var b=this;navigator.clipboard.writeText(document.getElementById('addr').textContent).then(function(){{b.textContent='Copied';setTimeout(function(){{b.textContent='Copy'}},1500)}}).catch(function(){{}})}}
</script></body></html>"""