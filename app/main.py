import asyncio
import json
import os
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Path as PathParam, Request, Response
from fastapi.responses import RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.datastructures import MutableHeaders
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .capture import capture_spotify
from .keys import Keys, KeyServiceDown
from .listener import Listener
from .spotify import SESSION_SECONDS, LoginError, NotInvited, Sessions
from .store import Store

ROOT = Path(__file__).parent.parent
TrackId = Annotated[str, PathParam(pattern=r"^[A-Za-z0-9]{22}$")]


class ManualKey(BaseModel):
    tonic: int = Field(ge=0, le=11)
    mode: Literal["major", "minor"]


class Listen(BaseModel):
    on: bool


class PageHeaders:
    """Headers that keep other sites from framing the page or running code in it."""

    def __init__(self, app, secure):
        self._app = app
        self._headers = {
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
                                       "connect-src 'self'; img-src 'self' data: https://*.scdn.co https://*.spotifycdn.com; "
                                       "base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-cache",
            **({"Strict-Transport-Security": "max-age=31536000"} if secure else {}),
        }

    async def __call__(self, scope, receive, send):
        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in self._headers.items():
                    headers.setdefault(name, value)
            await send(message)
        await self._app(scope, receive, send_with_headers)


def create_app(sessions, keys, listener, address="http://127.0.0.1:8000"):
    """`address` is where people open the app."""
    @asynccontextmanager
    async def lifespan(app):
        yield
        listener.stop()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    secure = address.startswith("https://")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", urlsplit(address).hostname])
    app.add_middleware(PageHeaders, secure=secure)
    session_cookie, login_cookie = ("__Host-session", "__Host-login") if secure else ("session", "login")

    def keep(response, name, value, seconds):
        response.set_cookie(name, value, max_age=seconds, secure=secure, httponly=True, samesite="lax")

    def account(request: Request):
        found = sessions.get(request.cookies.get(session_cookie))
        if not found:
            raise HTTPException(401, "sign in first")
        return found

    def can_listen():
        if not listener.can_listen:
            raise HTTPException(404, "no audio here")

    signed_in = [Depends(account)]
    hears = [Depends(account), Depends(can_listen)]

    @app.get("/login")
    async def login():
        url, secret = sessions.start_login()
        response = RedirectResponse(url)
        keep(response, login_cookie, secret, 600)
        return response

    @app.get("/callback")
    async def callback(request: Request, state: str = "", code: str = ""):
        try:
            if not code:
                raise LoginError
            token = await sessions.finish_login(code, state, request.cookies.get(login_cookie))
        except NotInvited:
            return RedirectResponse("/?login=not-invited")
        except LoginError:
            return RedirectResponse("/?login=failed")
        sessions.end(request.cookies.get(session_cookie))
        response = RedirectResponse("/")
        keep(response, session_cookie, token, SESSION_SECONDS)
        keep(response, login_cookie, "", 0)
        return response

    @app.post("/logout", status_code=204)
    async def logout(request: Request, response: Response):
        sessions.end(request.cookies.get(session_cookie))
        keep(response, session_cookie, "", 0)

    @app.get("/api/now")
    async def now(request: Request):
        spotify = sessions.get(request.cookies.get(session_cookie))
        state = await spotify.now() if spotify else {"status": "disconnected"}
        if spotify and listener.can_listen:
            listener.update(state)
        return {**state, "listen": listener.can_listen}

    @app.get("/api/live", dependencies=hears)
    async def live():
        async def events():
            last, sent = None, 0
            while True:
                state = listener.live()
                if state != last or time.monotonic() - sent > 15:
                    last, sent = state, time.monotonic()
                    yield f"data: {json.dumps(state)}\n\n"
                await asyncio.sleep(0.1)
        return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})

    @app.post("/api/listen", dependencies=hears)
    def listen(body: Listen):
        listener.start() if body.on else listener.stop()
        return listener.live()

    @app.get("/api/chords/{track_id}", dependencies=signed_in)
    async def chords(track_id: TrackId):
        return listener.chords(track_id)

    @app.get("/api/key/{track_id}", dependencies=signed_in)
    async def get_key(track_id: TrackId):
        try:
            key = await keys.get(track_id)
        except KeyServiceDown:
            raise HTTPException(502, "key service unavailable")
        listener.set_key(track_id, key["tonic"], key["mode"])
        return key

    @app.put("/api/key/{track_id}", dependencies=signed_in)
    async def set_key(track_id: TrackId, key: ManualKey):
        keys.set_manual(track_id, key.tonic, key.mode)
        return await get_key(track_id)

    @app.delete("/api/key/{track_id}", dependencies=signed_in)
    async def clear_key(track_id: TrackId):
        keys.clear_manual(track_id)
        return await get_key(track_id)

    app.mount("/", StaticFiles(directory=ROOT / "web", html=True))
    return app


def build():
    load_dotenv(ROOT / ".env")
    client_id = os.environ.get("SPOTIFY_CLIENT_ID")
    if not client_id:
        raise SystemExit("SPOTIFY_CLIENT_ID is missing from the .env file")
    redirect = os.environ.get("SPOTIFY_REDIRECT_URI", "http://127.0.0.1:8000/callback")
    store = Store(ROOT / "data" / "guitar.db")
    http = httpx.AsyncClient(timeout=10)
    store.delete("tokens")  # from before there were sessions
    return create_app(
        Sessions(client_id, redirect, store, http, time.time),
        Keys(store, http, time.time),
        Listener(store, capture_spotify if sys.platform == "win32" else None),
        redirect,
    )
