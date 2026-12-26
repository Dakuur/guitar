import numpy as np
import pytest

from app.listener import Listener, merge
from app.store import Store
from tests.test_chords import RATE, strum


def state(progress, track="a" * 22, status="playing", duration=200_000):
    return {"status": status, "progress_ms": progress, "track": {"id": track, "duration_ms": duration}}


@pytest.fixture
def listener(tmp_path):
    s = Store(tmp_path / "t.db")
    yield Listener(s, capture=None)
    s.close()


def test_merge_overwrites_only_what_was_heard():
    old = [[0, 1000, 9], [1000, 2000, 5]]
    assert merge(old, [(900, 0), (1100, 0)], 200) == [[0, 800, 9], [800, 1200, 0], [1200, 2000, 5]]


def test_merge_joins_equal_neighbours_and_keeps_gaps():
    assert merge([[0, 1000, 9]], [(1100, 9), (1300, 9)], 200) == [[0, 1400, 9]]
    assert merge([[0, 1000, 9]], [(5100, 9)], 200) == [[0, 1000, 9], [5000, 5200, 9]]


def test_heard_chords_are_saved_at_song_position(listener):
    listener.update(state(30_000), at=100.0)
    listener.feed(strum(9, True, 4), at=104.0)
    listener.update(state(34_000), at=104.0)
    (start, end, chord), = listener.chords("a" * 22)
    assert chord == 21
    assert 30_000 <= start < 30_800 and 33_000 < end <= 34_000


def test_skipped_song_does_not_inherit_chords(listener):
    listener.update(state(30_000), at=100.0)
    listener.feed(strum(9, True, 4), at=104.0)
    listener.update(state(2_000, track="b" * 22), at=104.0)
    assert listener.chords("a" * 22) == [] and listener.chords("b" * 22) == []


def test_seek_discards_what_cannot_be_placed(listener):
    listener.update(state(30_000), at=100.0)
    listener.feed(strum(9, True, 4), at=104.0)
    listener.update(state(90_000), at=104.0)
    assert listener.chords("a" * 22) == []


def test_small_clock_jitter_is_not_a_seek(listener):
    listener.update(state(30_000), at=100.0)
    listener.feed(strum(9, True, 4), at=104.0)
    listener.update(state(34_500), at=104.0)
    assert listener.chords("a" * 22)


def test_pause_hears_nothing(listener):
    listener.update(state(30_000, status="paused"), at=100.0)
    listener.feed(strum(9, True, 4), at=104.0)
    listener.update(state(30_000, status="paused"), at=104.0)
    assert listener.chords("a" * 22) == []


def test_silence_while_playing_is_reported(listener):
    listener.update(state(0), at=100.0)
    listener.feed(np.zeros(RATE * 6), at=106.0)
    assert listener.live()["status"] == "silent"
    listener.feed(strum(9, True), at=108.0)
    assert listener.live()["status"] == "listening"
    assert listener.live()["chord"] == 21


def test_live_is_off_until_started(listener):
    assert listener.live()["status"] == "off"


def test_version_grows_when_chords_are_saved(listener):
    before = listener.live()["version"]
    listener.update(state(30_000), at=100.0)
    listener.feed(strum(9, True, 4), at=104.0)
    listener.update(state(34_000), at=104.0)
    assert listener.live()["version"] > before


def test_capture_failure_is_reported(tmp_path):
    from app.capture import CaptureError

    def broken(stop, rate):
        raise CaptureError("not_running")
        yield

    s = Store(tmp_path / "x.db")
    listener = Listener(s, broken)
    listener.start()
    listener._thread.join(0.3)
    assert listener.live()["status"] == "not_running"
    listener.stop()
    s.close()


def test_stop_ends_the_capture(tmp_path):
    def endless(stop, rate):
        while not stop.wait(0.01):
            yield np.zeros(200)

    s = Store(tmp_path / "x.db")
    listener = Listener(s, endless)
    listener.start()
    thread = listener._thread
    listener.stop()
    assert not thread.is_alive() and listener.live()["status"] == "off"
    s.close()


def test_last_seconds_are_kept_when_the_next_song_follows(listener):
    listener.update(state(196_000), at=100.0)
    listener.feed(strum(9, True, 4), at=104.0)
    listener.update(state(1_000, track="b" * 22), at=105.0)
    assert listener.chords("a" * 22)[0][2] == 21
    assert listener.chords("b" * 22) == []


def test_saved_chords_have_no_hairline_gaps():
    assert merge([[0, 1000, 9]], [(1110, 5)], 200) == [[0, 1000, 9], [1000, 1210, 5]]
