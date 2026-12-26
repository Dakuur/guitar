import numpy as np
import pytest

from app.chords import NONE, ChordDetector

RATE = 22050


def tone(midi, seconds):
    t = np.arange(int(RATE * seconds)) / RATE
    f = 440 * 2 ** ((midi - 69) / 12)
    return sum(np.sin(2 * np.pi * f * h * t) / h ** 1.2 for h in range(1, 9)) * np.exp(-t * 0.8)


def strum(root, minor, seconds=2.0, power=False):
    low = 40 + (root - 4) % 12
    steps = (0, 7, 12) if power else (0, 7, 12, 15 if minor else 16, 19, 24)
    x = sum(tone(low + s, seconds) for s in steps)
    return 0.3 * x / np.abs(x).max()


def heard(audio, key=None):
    """Smoothed chords as [(time, chord)], fed in 20 ms blocks like the real capture."""
    d = ChordDetector(RATE)
    if key:
        d.set_key(*key)
    for i in range(0, len(audio), 441):
        block = audio[i:i + 441]
        d.feed(block, (i + len(block)) / RATE)
    return d.take()


def main_chord(path):
    values = [c for _, c in path]
    return max(set(values), key=values.count)


@pytest.mark.parametrize("chord", range(24))
def test_recognises_every_major_and_minor_chord(chord):
    assert main_chord(heard(strum(chord % 12, chord >= 12))) == chord


def test_survives_drums_and_distortion():
    noise = np.random.default_rng(1).normal(0, 0.03, RATE * 2)
    assert main_chord(heard(np.tanh(4 * strum(9, True)) * 0.3 + noise, (9, "minor"))) == 21


def test_key_settles_power_chords():
    audio = strum(9, False, power=True)
    assert main_chord(heard(audio, (9, "minor"))) == 21
    assert main_chord(heard(audio, (9, "major"))) == 9


def test_key_does_not_hide_a_foreign_chord():
    assert main_chord(heard(strum(10, False), (9, "major"))) == 10


def test_silence_is_no_chord():
    assert main_chord(heard(np.zeros(RATE * 2))) == NONE


def test_changes_land_at_the_right_time():
    path = heard(np.concatenate([strum(9, True), strum(5, False), strum(0, False), strum(7, False)]), (9, "minor"))
    changes = [(t, c) for (_, p), (t, c) in zip(path, path[1:]) if p != c]
    assert [c for _, c in changes] == [5, 0, 7]
    assert all(abs(t - want) < 0.4 for (t, _), want in zip(changes, (2, 4, 6)))


def test_live_chord_reacts_within_a_second():
    d = ChordDetector(RATE)
    d.feed(strum(9, True), 2.0)
    assert d.live == 21
    d.feed(strum(5, False)[:RATE], 3.0)
    assert d.live == 5


def test_take_empties_and_reset_forgets():
    d = ChordDetector(RATE)
    d.feed(strum(9, True), 2.0)
    assert d.take() and d.take() == []
    d.feed(strum(9, True), 4.0)
    d.reset()
    assert d.take() == [] and d.live == NONE
