import asyncio
import json
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Path as PathParam
from fastapi.responses import RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .capture import capture_spotify
from .keys import Keys, KeyServiceDown
from .listener import Listener
from .spotify import LoginError, Spotify
from .store import Store

ROOT = Path(__file__).parent.parent
TrackId = Annotated[str, PathParam(pattern=r"^[A-Za-z0-9]{22}$")]


class ManualKey(BaseModel):
    tonic: int = Field(ge=0, le=11)
    mode: Literal["major", "minor"]


class Listen(BaseModel):
    on: bool


def create_app(spotify, keys, listener):
    @asynccontextmanager
    async def lifespan(app):
        yield
        listener.stop()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    # No login of its own yet, so it only answers to this machine.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.get("/login")
    async def login():
        return RedirectResponse(spotify.login_url())

    @app.get("/callback")
    async def callback(state: str = "", code: str = ""):
        try:
            if not code:
                raise LoginError
            await spotify.finish_login(code, state)
        except LoginError:
            return RedirectResponse("/?login=failed")
        return RedirectResponse("/")

    @app.get("/api/now")
    async def now():
        state = await spotify.now()
        listener.update(state)
        return state

    @app.get("/api/live")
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

    @app.post("/api/listen")
    def listen(body: Listen):
        listener.start() if body.on else listener.stop()
        return listener.live()

    @app.get("/api/chords/{track_id}")
    async def chords(track_id: TrackId):
        return listener.chords(track_id)

    @app.get("/api/key/{track_id}")
    async def get_key(track_id: TrackId):
        try:
            key = await keys.get(track_id)
        except KeyServiceDown:
            raise HTTPException(502, "key service unavailable")
        listener.set_key(track_id, key["tonic"], key["mode"])
        return key

    @app.put("/api/key/{track_id}")
    async def set_key(track_id: TrackId, key: ManualKey):
        keys.set_manual(track_id, key.tonic, key.mode)
        return await get_key(track_id)

    @app.delete("/api/key/{track_id}")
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
    return create_app(
        Spotify(client_id, redirect, store, http, time.time),
        Keys(store, http, time.time),
        Listener(store, capture_spotify),
    )
