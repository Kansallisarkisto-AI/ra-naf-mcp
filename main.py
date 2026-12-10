import logging
import os

import uvicorn
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

from home import render_home
from meta import build_server, load_config
from usage_log import UsageLogMiddleware

MCP_PATH = "/" + os.getenv("MCP_PATH", "ra-naf-mcp").strip("/")  # no trailing slash: that is the address clients such as Claude use


class HeadMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        return Response(status_code=200) if request.method == "HEAD" else await call_next(request)


mcp = build_server()


@mcp.custom_route("/", methods=["GET"])
async def home(request: Request):
    """What a person sees when they open the address in a browser (the Space's App tab)."""
    scheme = request.headers.get("x-forwarded-proto", request.url.scheme)
    endpoint = f"{scheme}://{request.headers.get('host', request.url.netloc)}{MCP_PATH}"
    return HTMLResponse(render_home(load_config(), endpoint))


@mcp.custom_route("/health", methods=["GET"])
async def health(request: Request):
    return JSONResponse({"status": "ok"})


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = mcp.http_app(path=MCP_PATH)
    app.add_middleware(HeadMiddleware)
    app.add_middleware(UsageLogMiddleware, path_prefix=MCP_PATH)
    print(f"Running RA-NAF meta-server at {MCP_PATH} ...", flush=True)
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "7860")), log_level="info")