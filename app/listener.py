import threading
import time

import numpy as np

from .capture import CaptureError
from .chords import HOP_SECONDS, NONE, SILENCE_RMS, ChordDetector

RATE = 22050
SEEK_MS = 1500
SILENT_SECONDS = 5
UNWATCHED_SECONDS = 90
RETRY_SECONDS = 3


def merge(segments, heard, hop):
    """Write heard [(position_ms, chord)] over saved [[start, end, chord]]."""
    fresh = []
    for position, chord in heard:
        start, end = round(position - hop / 2), round(position + hop / 2)
        if fresh and start - fresh[-1][1] < hop / 2:
            if fresh[-1][2] == chord:
                fresh[-1][1] = end
                continue
            start = fresh[-1][1]
        fresh.append([start, end, chord])
    result = []
    for start, end, chord in segments:
        for f_start, f_end, _ in fresh:
            if f_end <= start or f_start >= end:
                continue
            if f_start > start:
                result.append([start, f_start, chord])
            start = f_end
        if start < end:
            result.append([start, end, chord])
    joined = []
    for segment in sorted(result + fresh):
        if joined and segment[0] - joined[-1][1] < hop / 2:
            if joined[-1][2] == segment[2]:
                joined[-1][1] = segment[1]
                continue
            segment[0] = joined[-1][1]
        joined.append(segment)
    return joined


class Listener:
    """Places the chords heard in Spotify's audio on the timeline of the current song."""

    def __init__(self, store, capture):
        self._store, self._capture = store, capture
        self._detector = ChordDetector(RATE)
        self._lock = threading.Lock()
        self._anchor = None  # (time, progress_ms, track) of the last confirmed playback
        self._key = (None, None)
        self._status = "off"
        self._version = 0
        self._last_sound = 0
        self._watched = 0
        self._thread = self._stop = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop = threading.Event()
        self._status = "starting"
        self._watched = time.monotonic()
        self._thread = threading.Thread(target=self._run, args=(self._stop,), daemon=True)
        self._thread.start()

    def stop(self):
        if self._thread:
            self._stop.set()
            self._thread.join(5)
            self._thread = None
        self._status = "off"
        with self._lock:
            self._detector.reset()

    def chords(self, track_id):
        return self._store.get(f"chords:{track_id}") or []

    def live(self):
        return {"status": self._status, "chord": self._detector.live, "version": self._version}

    def set_key(self, track_id, tonic, mode):
        with self._lock:
            self._key = (track_id, (tonic, mode))
            self._apply_key()

    def update(self, state, at=None):
        """Take a playback state. What was heard is saved only if it agrees with it."""
        at = time.monotonic() if at is None else at
        self._watched = time.monotonic()
        track = state.get("track")
        if not track and state["status"] not in ("idle", "disconnected"):
            return  # Spotify did not answer; wait for the next state.
        playing = state["status"] == "playing"
        with self._lock:
            progress = state.get("progress_ms", 0)
            confirmed = False
            if self._anchor and playing:
                since, start, old = self._anchor
                expected = start + (at - since) * 1000
                same = old["id"] == track["id"]
                # When one song follows another, the clock carries on into the next one.
                drift = progress - (expected if same else expected - old["duration_ms"])
                confirmed = abs(drift) < SEEK_MS
                if confirmed:
                    self._save(old, since, start)
                    if same:
                        progress = expected + 0.3 * drift
            if not confirmed or not same:
                self._detector.reset()
            if not self._anchor:
                self._last_sound = at
            self._anchor = (at, progress, track) if playing else None
            self._apply_key()

    def feed(self, samples, at):
        with self._lock:
            if self._anchor is None:
                self._status = "listening"
                return
            if np.sqrt(np.mean(samples ** 2)) >= SILENCE_RMS:
                self._last_sound = at
            self._status = "silent" if at - self._last_sound > SILENT_SECONDS else "listening"
            self._detector.feed(samples, at)

    def _apply_key(self):
        track_id, key = self._key
        current = self._anchor and self._anchor[2]["id"] == track_id
        self._detector.set_key(*(key if current else (None, None)))

    def _save(self, track, since, start):
        heard = [(start + (t - since) * 1000, chord) for t, chord in self._detector.take()]
        heard = [(p, chord) for p, chord in heard if 0 <= p <= track["duration_ms"]]
        if heard:
            merged = merge(self.chords(track["id"]), heard, HOP_SECONDS * 1000)
            self._store.set(f"chords:{track['id']}", merged)
            self._version += 1

    def _run(self, stop):
        while not stop.is_set():
            try:
                for samples in self._capture(stop, RATE):
                    now = time.monotonic()
                    self.feed(samples, now)
                    if now - self._watched > UNWATCHED_SECONDS:
                        self._status = "off"
                        return
            except CaptureError as e:
                self._status = str(e)
            stop.wait(RETRY_SECONDS)
