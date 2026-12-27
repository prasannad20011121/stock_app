"""Starts the app: API, background jobs and the built screens, all on this computer only."""
import logging
import os
import socket
import sys
import threading
import webbrowser
from contextlib import asynccontextmanager

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .api import backup, events, personal, portfolio, status, stocks, track
from .services import backup as keeper, jobs, live

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s", datefmt="%H:%M:%S")
logging.getLogger("httpx").setLevel(logging.WARNING)  # its messages include full web addresses, which can hold keys


@asynccontextmanager
async def lifespan(app: FastAPI):
    keeper.open_database()
    stop = threading.Event()
    for job in (jobs.loop, live.loop):
        threading.Thread(target=job, args=(stop,), name=job.__module__, daemon=True).start()
    yield
    stop.set()


app = FastAPI(title="Stock Analyser", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
# The app has no login, so only this computer's own pages may talk to it.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])


@app.middleware("http")
async def own_pages_only(request: Request, call_next):
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD") and origin and origin.split("://")[-1].split(":")[0] not in ("127.0.0.1", "localhost"):
        return JSONResponse({"detail": "Not allowed"}, 403)
    return await call_next(request)


for part in (stocks, personal, portfolio, events, backup, track, status):
    app.include_router(part.router, prefix="/api")


@app.get("/api/{rest:path}")
def unknown_api(rest: str):
    return JSONResponse({"detail": "Not found"}, 404)


if config.FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=config.FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def page(path: str):
        file = (config.FRONTEND_DIST / path).resolve()
        if path and file.is_file() and file.is_relative_to(config.FRONTEND_DIST):
            return FileResponse(file)
        return FileResponse(config.FRONTEND_DIST / "index.html", headers={"Cache-Control": "no-cache"})


def already_running(address: str) -> bool | None:
    """True if this app is on the port, False if something else is, None if the port is free."""
    with socket.socket() as s:
        s.settimeout(1)
        if s.connect_ex((config.HOST, config.PORT)):
            return None
    try:
        return "weights" in httpx.get(address + "/api/status", timeout=10).json()
    except (httpx.HTTPError, ValueError, TypeError):
        return False


def run() -> None:
    address = f"http://{config.HOST}:{config.PORT}"
    if not config.FRONTEND_DIST.exists():
        sys.exit("The screens are not built yet. Run 'npm install' and 'npm run build' in the frontend folder first.")
    quiet = os.getenv("NO_BROWSER") == "1"
    running = already_running(address)
    if running:
        if not quiet:
            print("\n  Stock Analyser is already running. Opening it in your browser.\n")
            webbrowser.open(address)
        return
    if running is False:
        sys.exit(f"\n  Another program is using port {config.PORT}. Add a line like PORT=8010 to the .env file and start again.\n")
    print(f"\n  Stock Analyser is running at {address}\n  Keep this window open. Close it to stop the app.\n")
    if not quiet:
        threading.Timer(1.5, webbrowser.open, (address,)).start()
    uvicorn.run(app, host=config.HOST, port=config.PORT, log_level="warning")
