import asyncio
import base64
import hashlib
from urllib.parse import parse_qs, urlparse

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.keys import Keys, KeyServiceDown
from app.listener import Listener
from app.main import create_app
from app.spotify import LoginError, NotInvited, Sessions
from app.store import Store

ID = "5CQ30WqJwcep0pYcV4AMNc"
TRACK = {
    "id": ID, "type": "track", "name": "Stairway to Heaven", "duration_ms": 480000,
    "artists": [{"name": "Led Zeppelin"}],
    "album": {"name": "Led Zeppelin IV", "images": [{"url": "https://i.scdn.co/a", "width": 640}]},
    "external_urls": {"spotify": f"https://open.spotify.com/track/{ID}"},
}


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


class World:
    """Stands in for Spotify and ReccoBeats at the HTTP boundary."""

    def __init__(self):
        self.requests = []
        self.playing = httpx.Response(200, json={"is_playing": True, "progress_ms": 5000, "item": TRACK})
        self.me = httpx.Response(200, json={"id": "someone"})
        self.token = httpx.Response(200, json={"access_token": "A1", "refresh_token": "R1", "expires_in": 3600})
        self.features = httpx.Response(200, json={"content": [{"key": 9, "mode": 0, "tempo": 82.4}]})

    def __call__(self, request):
        self.requests.append(request)
        source = {"accounts.spotify.com": self.token, "api.spotify.com": self.playing,
                  "api.reccobeats.com": self.features}[request.url.host]
        if request.url.path == "/v1/me":
            source = self.me
        if isinstance(source, Exception):
            raise source
        if callable(source):
            return source(request)
        return httpx.Response(source.status_code, headers=source.headers, content=source.content)

    def count(self, host):
        return sum(r.url.host == host and r.url.path != "/v1/me" for r in self.requests)


@pytest.fixture
def world():
    return World()


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    yield s
    s.close()


@pytest.fixture
def sessions(world, clock, store):
    http = httpx.AsyncClient(transport=httpx.MockTransport(world))
    return Sessions("cid", "http://127.0.0.1:8000/callback", store, http, clock)


@pytest.fixture
def spotify(sessions):
    return sessions.get(connect(sessions)[0])


@pytest.fixture
def keys(world, clock, store):
    return Keys(store, httpx.AsyncClient(transport=httpx.MockTransport(world)), clock)


run = asyncio.run


def silent_capture(stop, rate):
    while not stop.wait(0.01):
        yield np.zeros(200)


def connect(sessions):
    url, secret = sessions.start_login()
    q = parse_qs(urlparse(url).query)
    return run(sessions.finish_login("code", q["state"][0], secret)), q


def test_login_uses_pkce_and_no_secret(sessions, world):
    _, q = connect(sessions)
    body = parse_qs(world.requests[0].content.decode())
    digest = hashlib.sha256(body["code_verifier"][0].encode()).digest()
    assert q["code_challenge"][0] == base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    assert q["code_challenge_method"] == ["S256"]
    assert "client_secret" not in body


@pytest.mark.parametrize("secret", ["", "x", "forged.verifier", None])
def test_login_must_end_in_the_browser_that_started_it(sessions, world, secret):
    state = parse_qs(urlparse(sessions.start_login()[0]).query)["state"][0]
    with pytest.raises(LoginError):
        run(sessions.finish_login("code", state, secret))
    assert world.requests == []


def test_only_accounts_invited_in_spotify_get_in(sessions, world, store):
    world.me = httpx.Response(403)
    with pytest.raises(NotInvited):
        connect(sessions)
    assert store.names("session:") == []


def test_unknown_session_is_nobody(sessions):
    assert sessions.get("made-up") is None
    assert sessions.get(None) is None


def test_sessions_are_independent_and_not_stored_as_they_are(sessions, world, store):
    first = connect(sessions)[0]
    world.token = httpx.Response(200, json={"access_token": "B1", "refresh_token": "RB", "expires_in": 3600})
    second = connect(sessions)[0]
    run(sessions.get(first).now())
    assert world.requests[-1].headers["authorization"] == "Bearer A1"
    run(sessions.get(second).now())
    assert world.requests[-1].headers["authorization"] == "Bearer B1"
    assert not any(first in name or second in name for name in store.names("session:"))
    sessions.end(first)
    assert sessions.get(first) is None
    assert run(sessions.get(second).now())["status"] == "playing"


def test_a_session_ends_after_90_days(sessions, clock, store):
    token = connect(sessions)[0]
    clock.t += 90 * 86400 + 1
    assert sessions.get(token) is None
    assert store.names("session:") == []


def test_signing_out_during_a_refresh_is_final(sessions, world, clock, store):
    token = connect(sessions)[0]
    account = sessions.get(token)
    clock.t += 3600

    def refresh(request):
        sessions.end(token)
        return httpx.Response(200, json={"access_token": "A2", "expires_in": 3600})
    world.token = refresh
    assert run(account.now())["status"] == "disconnected"
    assert store.names("session:") == []


def test_reports_current_track(spotify):
    now = run(spotify.now())
    assert (now["status"], now["progress_ms"]) == ("playing", 5000)
    assert now["track"]["title"] == "Stairway to Heaven"
    assert now["track"]["artists"] == "Led Zeppelin"


def test_shares_a_recent_answer_and_advances_it(spotify, world, clock):
    run(spotify.now())
    clock.t += 1
    assert run(spotify.now())["progress_ms"] == 6000
    assert world.count("api.spotify.com") == 1


def test_idle_when_nothing_plays(spotify, world):
    world.playing = httpx.Response(204)
    assert run(spotify.now())["status"] == "idle"


def test_podcasts_are_not_songs(spotify, world):
    world.playing = httpx.Response(200, json={"is_playing": True, "currently_playing_type": "episode", "item": None})
    assert run(spotify.now())["status"] == "idle"


def saved(store):
    return store.get(store.names("session:")[0])


def test_expired_token_is_refreshed_and_rotated(spotify, world, clock, store):
    world.token = httpx.Response(200, json={"access_token": "A2", "refresh_token": "R2", "expires_in": 3600})
    clock.t += 3600
    assert run(spotify.now())["status"] == "playing"
    assert world.requests[-1].headers["authorization"] == "Bearer A2"
    assert saved(store)["refresh_token"] == "R2"


def test_refresh_without_new_refresh_token_keeps_the_old_one(spotify, world, clock, store):
    world.token = httpx.Response(200, json={"access_token": "A2", "expires_in": 3600})
    clock.t += 3600
    run(spotify.now())
    assert saved(store)["refresh_token"] == "R1"


def test_revoked_access_disconnects(spotify, world, clock, store):
    world.token = httpx.Response(400, json={"error": "invalid_grant"})
    clock.t += 3600
    assert run(spotify.now())["status"] == "disconnected"
    assert store.names("session:") == []


def test_rate_limit_stops_requests_until_it_passes(spotify, world, clock):
    world.playing = httpx.Response(429, headers={"retry-after": "30"})
    assert run(spotify.now()) == {"status": "limited", "retry_after": 30}
    clock.t += 10
    assert run(spotify.now())["retry_after"] == 20
    assert world.count("api.spotify.com") == 1


def test_network_failure_is_reported(spotify, world):
    world.playing = httpx.ConnectError("down")
    assert run(spotify.now())["status"] == "error"


def test_key_lookup_is_cached(keys, world):
    expected = {"tonic": 9, "mode": "minor", "tempo": 82.4, "source": "reccobeats"}
    assert run(keys.get(ID)) == expected
    assert run(keys.get(ID)) == expected
    assert world.count("api.reccobeats.com") == 1


@pytest.mark.parametrize("content", [[], [{"key": -1, "mode": 0, "tempo": 90}]])
def test_unknown_key_is_not_invented(keys, world, content):
    world.features = httpx.Response(200, json={"content": content})
    assert run(keys.get(ID))["tonic"] is None


def test_unknown_key_is_retried_next_day(keys, world, clock):
    world.features = httpx.Response(200, json={"content": []})
    run(keys.get(ID))
    run(keys.get(ID))
    assert world.count("api.reccobeats.com") == 1
    clock.t += 86401
    run(keys.get(ID))
    assert world.count("api.reccobeats.com") == 2


def test_service_failure_is_not_cached(keys, world):
    good, world.features = world.features, httpx.Response(503)
    with pytest.raises(KeyServiceDown):
        run(keys.get(ID))
    world.features = good
    assert run(keys.get(ID))["tonic"] == 9


def test_manual_key_wins_and_can_be_undone(keys):
    run(keys.get(ID))
    keys.set_manual(ID, 0, "major")
    k = run(keys.get(ID))
    assert (k["tonic"], k["mode"], k["source"], k["tempo"]) == (0, "major", "manual", 82.4)
    keys.clear_manual(ID)
    assert run(keys.get(ID))["source"] == "reccobeats"


def test_manual_key_works_when_the_service_is_down(keys, world):
    world.features = httpx.Response(503)
    keys.set_manual(ID, 4, "minor")
    assert run(keys.get(ID))["tonic"] == 4


def web(sessions, keys, store, capture=silent_capture, address="http://127.0.0.1:8000"):
    return TestClient(create_app(sessions, keys, Listener(store, capture), address), base_url=address)


@pytest.fixture
def visitor(sessions, keys, store):
    return web(sessions, keys, store)


def sign_in(client):
    r = client.get("/login", follow_redirects=False)
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    return client.get(f"/callback?code=c&state={state}", follow_redirects=False)


@pytest.fixture
def client(visitor):
    sign_in(visitor)
    return visitor


def test_a_visitor_sees_the_page_but_no_data(visitor):
    assert "text/html" in visitor.get("/").headers["content-type"]
    assert visitor.get("/api/now").json()["status"] == "disconnected"
    for method, path in [("GET", "/api/live"), ("POST", "/api/listen"), ("GET", f"/api/chords/{ID}"),
                         ("GET", f"/api/key/{ID}"), ("PUT", f"/api/key/{ID}"), ("DELETE", f"/api/key/{ID}")]:
        assert visitor.request(method, path, json={"on": True, "tonic": 1, "mode": "major"}).status_code == 401, path


def test_login_round_trip(visitor):
    r = sign_in(visitor)
    assert r.headers["location"] == "/"
    cookie = next(c for c in r.headers.get_list("set-cookie") if c.startswith("session="))
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert visitor.get("/api/now").json()["status"] == "playing"


def test_sign_out(client, store):
    assert client.post("/logout").status_code == 204
    assert client.get("/api/now").json()["status"] == "disconnected"
    assert store.names("session:") == []


def test_on_https_the_cookies_only_travel_encrypted(sessions, keys, store):
    r = sign_in(web(sessions, keys, store, address="https://guitar.example"))
    cookies = r.headers.get_list("set-cookie")
    assert cookies and all(c.startswith("__Host-") and "Secure" in c for c in cookies)
    assert "strict-transport-security" in r.headers


def test_login_failures_return_home(visitor, world):
    r = visitor.get("/callback?error=access_denied&state=x", follow_redirects=False)
    assert r.headers["location"] == "/?login=failed"
    world.me = httpx.Response(403)
    assert sign_in(visitor).headers["location"] == "/?login=not-invited"


def test_the_page_cannot_be_framed_or_run_foreign_code(visitor):
    policy = visitor.get("/").headers["content-security-policy"]
    assert "frame-ancestors 'none'" in policy and "script-src 'self'" in policy


def test_without_audio_there_is_nothing_to_listen_to(sessions, keys, store):
    client = web(sessions, keys, store, capture=None)
    sign_in(client)
    assert client.get("/api/now").json()["listen"] is False
    assert client.post("/api/listen", json={"on": True}).status_code == 404
    assert client.get("/api/live").status_code == 404


def test_key_endpoints(client):
    assert client.get(f"/api/key/{ID}").json()["tonic"] == 9
    assert client.put(f"/api/key/{ID}", json={"tonic": 0, "mode": "major"}).json()["source"] == "manual"
    assert client.delete(f"/api/key/{ID}").json()["source"] == "reccobeats"


def test_key_endpoints_validate_input(client):
    assert client.put(f"/api/key/{ID}", json={"tonic": 12, "mode": "major"}).status_code == 422
    assert client.get("/api/key/not-an-id").status_code == 422


def test_key_service_failure_is_a_502(client, world):
    world.features = httpx.Response(503)
    assert client.get(f"/api/key/{ID}").status_code == 502


def test_foreign_host_is_rejected(client):
    assert client.get("/api/now", headers={"host": "evil.example"}).status_code == 400


def test_chords_of_an_unheard_song_are_empty(client):
    assert client.get(f"/api/chords/{ID}").json() == []


def test_listening_can_be_switched(client):
    assert client.post("/api/listen", json={"on": True}).json()["status"] != "off"
    assert client.post("/api/listen", json={"on": False}).json()["status"] == "off"
