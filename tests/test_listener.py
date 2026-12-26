import numpy as np
import pytest

from app.listener import Evidence, Listener
from app.store import Store
from tests.test_chords import RATE, strum


def state(progress, track="a" * 22, status="playing", duration=200_000):
    return {"status": status, "progress_ms": progress, "track": {"id": track, "duration_ms": duration}}


@pytest.fixture
def listener(tmp_path):
    s = Store(tmp_path / "t.db")
    yield Listener(s, capture=None)
    s.close()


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


def row(chord, strength=0.4):
    scores = np.full(25, 0.3)
    scores[chord] += strength
    return scores


def heard(chord, start, end, strength=0.4):
    return [(ms + 100, row(chord, strength)) for ms in range(start, end, 200)]


def test_evidence_becomes_segments():
    e = Evidence(60_000)
    e.add(heard(9, 0, 4000) + heard(5, 4000, 8000))
    assert e.segments(None) == [[0, 4000, 9], [4000, 8000, 5]]


def test_unheard_parts_stay_empty_and_missing_frames_do_not_matter():
    e = Evidence(60_000)
    e.add(heard(9, 0, 2000) + heard(9, 2200, 4000) + heard(9, 20_000, 24_000))
    assert e.segments(None) == [[0, 4000, 9], [20_000, 24_000, 9]]


def test_listens_add_up_instead_of_replacing():
    e = Evidence(60_000)
    e.add(heard(9, 0, 4000, 0.6))
    e.add(heard(5, 0, 4000, 0.2))
    assert e.segments(None) == [[0, 4000, 9]]


def test_evidence_survives_saving():
    e = Evidence(60_000)
    e.add(heard(9, 0, 4000))
    again = Evidence(60_000, e.dump())
    assert again.segments(None) == e.segments(None)


def test_correcting_the_key_decides_the_chords_again(listener):
    power = strum(9, False, 4, power=True)
    listener.update(state(30_000), at=100.0)
    listener.set_key("a" * 22, 9, "major")
    listener.feed(power, at=104.0)
    listener.update(state(34_000), at=104.0)
    assert {c for _, _, c in listener.chords("a" * 22)} == {9}
    version = listener.live()["version"]
    listener.set_key("a" * 22, 9, "minor")
    assert {c for _, _, c in listener.chords("a" * 22)} == {21}
    assert listener.live()["version"] > version
