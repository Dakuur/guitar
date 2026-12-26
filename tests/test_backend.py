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
from app.spotify import LoginError, Spotify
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
        self.token = httpx.Response(200, json={"access_token": "A1", "refresh_token": "R1", "expires_in": 3600})
        self.features = httpx.Response(200, json={"content": [{"key": 9, "mode": 0, "tempo": 82.4}]})

    def __call__(self, request):
        self.requests.append(request)
        source = {"accounts.spotify.com": self.token, "api.spotify.com": self.playing,
                  "api.reccobeats.com": self.features}[request.url.host]
        if isinstance(source, Exception):
            raise source
        if callable(source):
            return source(request)
        return httpx.Response(source.status_code, headers=source.headers, content=source.content)

    def count(self, host):
        return sum(r.url.host == host for r in self.requests)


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
def spotify(world, clock, store):
    http = httpx.AsyncClient(transport=httpx.MockTransport(world))
    return Spotify("cid", "http://127.0.0.1:8000/callback", store, http, clock)


@pytest.fixture
def keys(world, clock, store):
    return Keys(store, httpx.AsyncClient(transport=httpx.MockTransport(world)), clock)


run = asyncio.run


def silent_capture(stop, rate):
    while not stop.wait(0.01):
        yield np.zeros(200)


def connect(spotify):
    q = parse_qs(urlparse(spotify.login_url()).query)
    run(spotify.finish_login("code", q["state"][0]))
    return q


def test_login_uses_pkce_and_no_secret(spotify, world):
    q = connect(spotify)
    body = parse_qs(world.requests[0].content.decode())
    digest = hashlib.sha256(body["code_verifier"][0].encode()).digest()
    assert q["code_challenge"][0] == base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    assert q["code_challenge_method"] == ["S256"]
    assert "client_secret" not in body


def test_login_rejects_unknown_state(spotify, world):
    spotify.login_url()
    with pytest.raises(LoginError):
        run(spotify.finish_login("code", "forged"))
    assert world.requests == []


def test_disconnected_without_login(spotify):
    assert run(spotify.now())["status"] == "disconnected"


def test_reports_current_track(spotify):
    connect(spotify)
    now = run(spotify.now())
    assert (now["status"], now["progress_ms"]) == ("playing", 5000)
    assert now["track"]["title"] == "Stairway to Heaven"
    assert now["track"]["artists"] == "Led Zeppelin"


def test_shares_a_recent_answer_and_advances_it(spotify, world, clock):
    connect(spotify)
    run(spotify.now())
    clock.t += 1
    assert run(spotify.now())["progress_ms"] == 6000
    assert world.count("api.spotify.com") == 1


def test_idle_when_nothing_plays(spotify, world):
    connect(spotify)
    world.playing = httpx.Response(204)
    assert run(spotify.now())["status"] == "idle"


def test_podcasts_are_not_songs(spotify, world):
    connect(spotify)
    world.playing = httpx.Response(200, json={"is_playing": True, "currently_playing_type": "episode", "item": None})
    assert run(spotify.now())["status"] == "idle"


def test_expired_token_is_refreshed_and_rotated(spotify, world, clock, store):
    connect(spotify)
    world.token = httpx.Response(200, json={"access_token": "A2", "refresh_token": "R2", "expires_in": 3600})
    clock.t += 3600
    assert run(spotify.now())["status"] == "playing"
    assert world.requests[-1].headers["authorization"] == "Bearer A2"
    assert store.get_tokens()["refresh_token"] == "R2"


def test_refresh_without_new_refresh_token_keeps_the_old_one(spotify, world, clock, store):
    connect(spotify)
    world.token = httpx.Response(200, json={"access_token": "A2", "expires_in": 3600})
    clock.t += 3600
    run(spotify.now())
    assert store.get_tokens()["refresh_token"] == "R1"


def test_revoked_access_disconnects(spotify, world, clock, store):
    connect(spotify)
    world.token = httpx.Response(400, json={"error": "invalid_grant"})
    clock.t += 3600
    assert run(spotify.now())["status"] == "disconnected"
    assert store.get_tokens() is None


def test_rate_limit_stops_requests_until_it_passes(spotify, world, clock):
    connect(spotify)
    world.playing = httpx.Response(429, headers={"retry-after": "30"})
    assert run(spotify.now()) == {"status": "limited", "retry_after": 30}
    clock.t += 10
    assert run(spotify.now())["retry_after"] == 20
    assert world.count("api.spotify.com") == 1


def test_network_failure_is_reported(spotify, world):
    connect(spotify)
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


@pytest.fixture
def client(spotify, keys, store):
    return TestClient(create_app(spotify, keys, Listener(store, silent_capture)), base_url="http://127.0.0.1:8000")


def test_page_and_state(client):
    assert "text/html" in client.get("/").headers["content-type"]
    assert client.get("/api/now").json() == {"status": "disconnected"}


def test_login_round_trip(client):
    r = client.get("/login", follow_redirects=False)
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    r = client.get(f"/callback?code=c&state={state}", follow_redirects=False)
    assert r.headers["location"] == "/"
    assert client.get("/api/now").json()["status"] == "playing"


def test_cancelled_login_returns_home(client):
    r = client.get("/callback?error=access_denied&state=x", follow_redirects=False)
    assert r.headers["location"] == "/?login=failed"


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
