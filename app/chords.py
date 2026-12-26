"""Audio to chords. 0-11 are major chords from C, 12-23 minor, NONE is no chord."""
import numpy as np

NONE = 24
FRAME_SECONDS = 0.74
HOP_SECONDS = 0.2
SILENCE_RMS = 0.003
SHARPNESS = 8.0      # how much one frame counts
BASS_WEIGHT = 0.25
KEY_BONUS = 0.1
NO_CHORD_SCORE = 0.3
# Evidence needed to change chord. The live chord settles for less, to react sooner.
SWITCH_COST, LIVE_SWITCH_COST = 8.0, 5.0
LIVE_LEAD = 0.8      # share of that cost a new live chord must lead by
PARALLEL_COST = 5.0  # extra, between major and minor on the same root
FOREIGN_COST = 5.0   # extra, into a chord outside the key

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


def _rules(key, switch_cost):
    """Bonus of every chord and cost of every change, given (tonic, mode) or None."""
    bonus, cost = np.zeros(25), np.full((25, 25), switch_cost)
    if key and key[0] is not None:
        tonic, mode = key
        inside = [(chord + tonic) % 12 + chord // 12 * 12 for chord in DIATONIC[mode]]
        bonus[inside] = KEY_BONUS
        foreign = np.ones(25, bool)
        foreign[inside + [NONE]] = False
        cost[:, foreign] += FOREIGN_COST
    chords = np.arange(24)
    cost[chords, (chords + 12) % 24] += PARALLEL_COST
    np.fill_diagonal(cost, 0)
    return bonus, cost


def _advance(path_score, scores, rules):
    """One Viterbi step: the new score of ending in each chord, and where it came from."""
    bonus, cost = rules
    options = path_score[:, None] - cost
    back = options.argmax(axis=0)
    path_score = options[back, np.arange(25)] + SHARPNESS * (scores + bonus)
    return path_score - path_score.max(), back


def smooth(scores, key):
    """The most plausible sequence of chords for consecutive frames of scores."""
    rules, path_score, backs = _rules(key, SWITCH_COST), np.zeros(25), []
    for row in scores:
        path_score, back = _advance(path_score, row, rules)
        backs.append(back)
    path = [int(path_score.argmax())] if backs else []
    for back in reversed(backs[1:]):
        path.append(int(back[path[-1]]))
    return path[::-1]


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
        self.set_key(None, None)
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
        self._frames = []
        self.live = NONE

    def set_key(self, tonic, mode):
        self._live_rules = _rules((tonic, mode), LIVE_SWITCH_COST)

    def feed(self, samples, at):
        """Add samples whose last one was heard at time `at`, in seconds."""
        self._buffer = np.concatenate([self._buffer, samples])
        while len(self._buffer) >= self._frame:
            center = at - (len(self._buffer) - self._frame / 2) / self._rate
            scores = self._score(self._buffer[:self._frame])
            self._frames.append((center, scores))
            self.hear(scores)
            self._buffer = self._buffer[self._hop:]

    def hear(self, scores):
        """Update the live chord, which only gives way to one that is clearly ahead."""
        self._path_score, _ = _advance(self._path_score, scores, self._live_rules)
        best = int(self._path_score.argmax())
        needed = LIVE_LEAD * self._live_rules[1][self.live, best]
        if self._path_score[best] - self._path_score[self.live] >= needed:
            self.live = best

    def take(self):
        """[(time, scores)] of the frames heard since the last call."""
        frames, self._frames = self._frames, []
        return frames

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
        scores[:24] = self._chords @ _unit(treble) + BASS_WEIGHT * np.tile(bass, 2)
        scores[NONE] = NO_CHORD_SCORE
        return scores
