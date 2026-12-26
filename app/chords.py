"""Audio to chords. 0-11 are major chords from C, 12-23 minor, NONE is no chord."""
import numpy as np

NONE = 24
FRAME_SECONDS = 0.74
HOP_SECONDS = 0.2
SILENCE_RMS = 0.003
SHARPNESS = 8.0      # how much one frame counts
SWITCH_COST = 3.5    # evidence needed to leave a chord
BASS_WEIGHT = 0.25
KEY_BONUS = 0.08
NO_CHORD_SCORE = 0.3

DIATONIC = {
    "major": [0, 5, 7, 12 + 2, 12 + 4, 12 + 9],
    "minor": [12 + 0, 12 + 5, 12 + 7, 3, 8, 10, 7],
}


def _unit(v):
    v = v - v.mean(axis=-1, keepdims=True)
    return v / (np.linalg.norm(v, axis=-1, keepdims=True) + 1e-9)


def _templates():
    rows = np.zeros((24, 12))
    for chord in range(24):
        for interval in (0, 3 if chord >= 12 else 4, 7):
            for harmonic, gain in ((0, 1), (7, 0.25), (4, 0.1)):
                rows[chord, (chord + interval + harmonic) % 12] += gain
    return _unit(rows)


class ChordDetector:
    def __init__(self, rate):
        self._rate = rate
        self._frame = int(FRAME_SECONDS * rate)
        self._hop = int(HOP_SECONDS * rate)
        self._window = np.hanning(self._frame)
        freqs = np.fft.rfftfreq(self._frame, 1 / rate)
        self._treble = self._bank(freqs, 120, 2000)
        self._bass = self._bank(freqs, 50, 200)
        self._chords = _templates()
        self._bonus = np.zeros(24)
        self.reset()

    @staticmethod
    def _bank(freqs, low, high):
        bins = (freqs > low) & (freqs < high)
        midi = 69 + 12 * np.log2(freqs[bins] / 440)
        distance = (midi - np.arange(12)[:, None] + 6) % 12 - 6
        return bins, np.exp(-0.5 * (distance / 0.2) ** 2)

    def reset(self):
        self._buffer = np.zeros(0)
        self._path_score = np.zeros(25)
        self._times, self._back = [], []
        self.live = NONE

    def set_key(self, tonic, mode):
        self._bonus = np.zeros(24)
        if tonic is not None:
            for chord in DIATONIC[mode]:
                self._bonus[(chord + tonic) % 12 + chord // 12 * 12] = KEY_BONUS

    def feed(self, samples, at):
        """Add samples whose last one was heard at time `at`, in seconds."""
        self._buffer = np.concatenate([self._buffer, samples])
        while len(self._buffer) >= self._frame:
            center = at - (len(self._buffer) - self._frame / 2) / self._rate
            self._step(self._score(self._buffer[:self._frame]), center)
            self._buffer = self._buffer[self._hop:]

    def take(self):
        """Smoothed [(time, chord)] since the last call."""
        chord, path = self.live, []
        for time, back in zip(reversed(self._times), reversed(self._back)):
            path.append((time, chord))
            chord = int(back[chord])
        self._times, self._back = [], []
        return path[::-1]

    def _score(self, frame):
        scores = np.zeros(25)
        if np.sqrt(np.mean(frame ** 2)) < SILENCE_RMS:
            scores[NONE] = 1
            return scores
        spectrum = np.abs(np.fft.rfft(frame * self._window)) / self._frame
        treble, bass = (
            weights @ np.log1p(200 * spectrum[bins]) for bins, weights in (self._treble, self._bass))
        bass = bass - bass.min()
        bass /= np.linalg.norm(bass) + 1e-9
        scores[:24] = self._chords @ _unit(treble) + BASS_WEIGHT * np.tile(bass, 2) + self._bonus
        scores[NONE] = NO_CHORD_SCORE
        return scores

    def _step(self, scores, time):
        # Viterbi with one fixed cost for any change of chord.
        best = int(self._path_score.argmax())
        change = self._path_score[best] - SWITCH_COST
        stay = self._path_score >= change
        self._times.append(time)
        self._back.append(np.where(stay, np.arange(25), best))
        self._path_score = np.maximum(self._path_score, change) + SHARPNESS * scores
        self._path_score -= self._path_score.max()
        self.live = int(self._path_score.argmax())
