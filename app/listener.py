import base64
import threading
import time

import numpy as np

from .capture import CaptureError
from .chords import HOP_SECONDS, SILENCE_RMS, ChordDetector, smooth

RATE = 22050
SEEK_MS = 1500
SILENT_SECONDS = 5
UNWATCHED_SECONDS = 90
RETRY_SECONDS = 3
SLOT_MS = round(HOP_SECONDS * 1000)
MAX_LISTENS = 8       # so that newer listens keep some weight
MAX_MISSING_SLOTS = 5  # longer gaps were never heard


class Evidence:
    """How well each chord fits each moment of a song, averaged over every listen."""

    def __init__(self, duration_ms, saved=None):
        slots = duration_ms // SLOT_MS + 1
        self._table = np.zeros((slots, 26), "<f2")  # listens, then the 25 scores
        if saved:
            table = np.frombuffer(base64.b64decode(saved), "<f2").reshape(-1, 26)[:slots]
            self._table[:len(table)] = table

    def dump(self):
        return base64.b64encode(self._table.tobytes()).decode()

    def add(self, frames):
        """Add [(position_ms, scores)] from one listen."""
        for position, scores in frames:
            row = self._table[int(position // SLOT_MS)]
            listens = min(row[0] + 1, MAX_LISTENS)
            row[1:] += (scores - row[1:]) / listens
            row[0] = listens

    def segments(self, key):
        """[[start_ms, end_ms, chord]] of everything heard, decided over the whole song."""
        heard = np.flatnonzero(self._table[:, 0])
        result = []
        for run in np.split(heard, np.flatnonzero(np.diff(heard) > MAX_MISSING_SLOTS) + 1):
            if not len(run):
                continue
            rows = self._table[run[0]:run[-1] + 1, 1:].astype(float)
            start = int(run[0])
            chords = smooth(rows, key)
            for i in range(1, len(chords) + 1):
                if i == len(chords) or chords[i] != chords[i - 1]:
                    result.append([start * SLOT_MS, (int(run[0]) + i) * SLOT_MS, chords[i - 1]])
                    start = int(run[0]) + i
        return result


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

    @property
    def can_listen(self):
        return self._capture is not None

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
            changed = self._key != (track_id, (tonic, mode))
            self._key = (track_id, (tonic, mode))
            self._apply_key()
            if changed and self._anchor and self._anchor[2]["id"] == track_id:
                self._decide(self._anchor[2], [])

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

    def _key_of(self, track_id):
        return self._key[1] if self._key[0] == track_id else (None, None)

    def _apply_key(self):
        self._detector.set_key(*(self._key_of(self._anchor[2]["id"]) if self._anchor else (None, None)))

    def _save(self, track, since, start):
        heard = [(start + (t - since) * 1000, scores) for t, scores in self._detector.take()]
        self._decide(track, [(p, scores) for p, scores in heard if 0 <= p <= track["duration_ms"]])

    def _decide(self, track, heard):
        """Add what was heard and work out the chords of the song again."""
        name = f"evidence:{track['id']}"
        saved = self._store.get(name)
        if not heard and not saved:
            return
        evidence = Evidence(track["duration_ms"], saved)
        if heard:
            evidence.add(heard)
            self._store.set(name, evidence.dump())
        self._store.set(f"chords:{track['id']}", evidence.segments(self._key_of(track["id"])))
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
