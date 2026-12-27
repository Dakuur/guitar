import asyncio
import base64
import hashlib
import secrets
from urllib.parse import urlencode

import httpx

TOKEN_URL = "https://accounts.spotify.com/api/token"
NOW_URL = "https://api.spotify.com/v1/me/player/currently-playing"
ME_URL = "https://api.spotify.com/v1/me"
SHARE_SECONDS = 2
SESSION_SECONDS = 90 * 86400


class LoginError(Exception):
    pass


class Disconnected(Exception):
    pass


class NotInvited(LoginError):
    """Spotify only lets in the accounts added to the app in its dashboard."""


class Sessions:
    """People signed in with Spotify. Each browser has its own session and Spotify access."""

    def __init__(self, client_id, redirect_uri, store, http, clock):
        self._client_id, self._redirect_uri = client_id, redirect_uri
        self._store, self._http, self._clock = store, http, clock
        self._accounts = {}
        self._limit = {"until": 0}  # Spotify counts the requests of the whole app

    def start_login(self):
        """(address to go to, secret that the same browser has to bring back)"""
        state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(64)
        digest = hashlib.sha256(verifier.encode()).digest()
        return "https://accounts.spotify.com/authorize?" + urlencode({
            "client_id": self._client_id,
            "response_type": "code",
            "redirect_uri": self._redirect_uri,
            "scope": "user-read-currently-playing",
            "state": state,
            "show_dialog": "true",
            "code_challenge_method": "S256",
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
        }), f"{state}.{verifier}"

    async def finish_login(self, code, state, secret):
        """The token of a new session."""
        expected, _, verifier = (secret or "").partition(".")
        if not verifier or not secrets.compare_digest(expected.encode(), state.encode()):
            raise LoginError
        try:
            tokens = await request_tokens(self._http, self._clock, {
                "client_id": self._client_id, "grant_type": "authorization_code", "code": code,
                "redirect_uri": self._redirect_uri, "code_verifier": verifier,
            })
            r = await self._http.get(ME_URL, headers={"Authorization": f"Bearer {tokens['access_token']}"})
            if r.status_code == 403:
                raise NotInvited
            r.raise_for_status()
        except (httpx.HTTPError, Disconnected) as e:
            raise LoginError from e
        token = secrets.token_urlsafe(32)
        self._forget_old()
        self._store.set(self._name(token), {**tokens, "until": self._clock() + SESSION_SECONDS})
        return token

    def get(self, token):
        """The Spotify of whoever has this token, or None."""
        name = self._name(token or "")
        session = self._store.get(name)
        if not session or session["until"] < self._clock():
            self._drop(name)
            return None
        if name not in self._accounts:
            self._accounts[name] = Spotify(self._client_id, name, self._store, self._http, self._clock, self._limit)
        return self._accounts[name]

    def end(self, token):
        self._drop(self._name(token or ""))

    @staticmethod
    def _name(token):
        # A copy of the database must not be enough to sign in.
        return "session:" + hashlib.sha256(token.encode()).hexdigest()

    def _drop(self, name):
        self._store.delete(name)
        self._accounts.pop(name, None)

    def _forget_old(self):
        for name in self._store.names("session:"):
            if self._store.get(name)["until"] < self._clock():
                self._drop(name)


async def request_tokens(http, clock, fields):
    r = await http.post(TOKEN_URL, data=fields)
    if r.status_code == 400:
        raise Disconnected
    r.raise_for_status()
    t = r.json()
    return {"access_token": t["access_token"], "refresh_token": t.get("refresh_token", fields.get("refresh_token")),
            "expires_at": clock() + t["expires_in"]}


class Spotify:
    """What one signed-in person is playing."""

    def __init__(self, client_id, name, store, http, clock, limit):
        self._client_id, self._name = client_id, name
        self._store, self._http, self._clock = store, http, clock
        self._limit = limit
        self._last = None
        self._lock = asyncio.Lock()

    async def now(self):
        # One request at a time: refresh tokens rotate, and tabs share the answer.
        async with self._lock:
            wait = self._limit["until"] - self._clock()
            if wait > 0:
                return {"status": "limited", "retry_after": round(wait)}
            if not self._last or self._clock() - self._last[0] >= SHARE_SECONDS:
                try:
                    state = await self._fetch()
                except Disconnected:
                    self._store.delete(self._name)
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
            self._limit["until"] = self._clock() + wait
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
        tokens = self._store.get(self._name)
        if not tokens:
            raise Disconnected
        if tokens["expires_at"] - self._clock() < 60:
            return await self._refresh()
        return tokens["access_token"]

    async def _refresh(self):
        session = self._store.get(self._name)
        if not session:
            raise Disconnected
        tokens = await request_tokens(self._http, self._clock, {
            "client_id": self._client_id, "grant_type": "refresh_token", "refresh_token": session["refresh_token"]})
        if not self._store.get(self._name):
            raise Disconnected  # signed out meanwhile
        self._store.set(self._name, {**session, **tokens})
        return tokens["access_token"]
