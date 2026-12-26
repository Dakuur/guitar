import asyncio
import base64
import hashlib
import secrets
from urllib.parse import urlencode

import httpx

TOKEN_URL = "https://accounts.spotify.com/api/token"
NOW_URL = "https://api.spotify.com/v1/me/player/currently-playing"
SHARE_SECONDS = 2


class LoginError(Exception):
    pass


class Disconnected(Exception):
    pass


class Spotify:
    def __init__(self, client_id, redirect_uri, store, http, clock):
        self._client_id, self._redirect_uri = client_id, redirect_uri
        self._store, self._http, self._clock = store, http, clock
        self._pending = None
        self._last = None
        self._blocked_until = 0
        self._lock = asyncio.Lock()

    def login_url(self):
        state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(64)
        self._pending = (state, verifier)
        digest = hashlib.sha256(verifier.encode()).digest()
        return "https://accounts.spotify.com/authorize?" + urlencode({
            "client_id": self._client_id,
            "response_type": "code",
            "redirect_uri": self._redirect_uri,
            "scope": "user-read-currently-playing",
            "state": state,
            "code_challenge_method": "S256",
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
        })

    async def finish_login(self, code, state):
        if not self._pending or not secrets.compare_digest(self._pending[0].encode(), state.encode()):
            raise LoginError
        verifier, self._pending = self._pending[1], None
        try:
            await self._request_token({
                "grant_type": "authorization_code", "code": code,
                "redirect_uri": self._redirect_uri, "code_verifier": verifier,
            })
        except (httpx.HTTPError, Disconnected) as e:
            raise LoginError from e
        self._last = None

    async def now(self):
        # One request at a time: refresh tokens rotate, and tabs share the answer.
        async with self._lock:
            wait = self._blocked_until - self._clock()
            if wait > 0:
                return {"status": "limited", "retry_after": round(wait)}
            if not self._last or self._clock() - self._last[0] >= SHARE_SECONDS:
                try:
                    state = await self._fetch()
                except Disconnected:
                    self._store.delete("tokens")
                    self._last = None
                    return {"status": "disconnected"}
                except (httpx.HTTPError, ValueError):
                    return {"status": "error", "detail": "network"}
                if state["status"] in ("limited", "error"):
                    return state
                self._last = (self._clock(), state)
            at, state = self._last
            if state["status"] == "playing":
                state = {**state, "progress_ms": state["progress_ms"] + round((self._clock() - at) * 1000)}
            return state

    async def _fetch(self):
        r = await self._get(await self._access_token())
        if r.status_code == 401:
            r = await self._get(await self._refresh())
            if r.status_code == 401:
                raise Disconnected
        if r.status_code == 204:
            return {"status": "idle"}
        if r.status_code == 429:
            wait = int(r.headers.get("retry-after", 30))
            self._blocked_until = self._clock() + wait
            return {"status": "limited", "retry_after": wait}
        if r.status_code == 403:
            return {"status": "error", "detail": "forbidden"}
        r.raise_for_status()
        data = r.json()
        item = data.get("item")
        if not item or item.get("type") != "track" or not item.get("id"):
            return {"status": "idle"}
        images = item["album"]["images"]
        return {
            "status": "playing" if data["is_playing"] else "paused",
            "progress_ms": data.get("progress_ms") or 0,
            "track": {
                "id": item["id"],
                "title": item["name"],
                "artists": ", ".join(a["name"] for a in item["artists"]),
                "album": item["album"]["name"],
                "image": images[0]["url"] if images else None,
                "url": item["external_urls"].get("spotify"),
                "duration_ms": item["duration_ms"],
            },
        }

    async def _get(self, token):
        return await self._http.get(NOW_URL, headers={"Authorization": f"Bearer {token}"})

    async def _access_token(self):
        tokens = self._store.get_tokens()
        if not tokens:
            raise Disconnected
        if tokens["expires_at"] - self._clock() < 60:
            return await self._refresh()
        return tokens["access_token"]

    async def _refresh(self):
        old = self._store.get_tokens()["refresh_token"]
        return await self._request_token({"grant_type": "refresh_token", "refresh_token": old}, old)

    async def _request_token(self, fields, old_refresh=None):
        r = await self._http.post(TOKEN_URL, data={"client_id": self._client_id, **fields})
        if r.status_code == 400:
            raise Disconnected
        r.raise_for_status()
        t = r.json()
        self._store.set("tokens", {
            "access_token": t["access_token"],
            "refresh_token": t.get("refresh_token", old_refresh),
            "expires_at": self._clock() + t["expires_in"],
        })
        return t["access_token"]
