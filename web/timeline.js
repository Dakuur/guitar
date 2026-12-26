export function chordAt(segments, ms) {
  return segments.find(([start, end]) => ms >= start && ms < end)?.[2] ?? null;
}

/** Spotify's position wobbles a little: ease into small differences, jump on real seeks. */
export function settle(previous, next) {
  if (previous?.track.id !== next.track.id || previous.status !== 'playing' || next.status !== 'playing') return next;
  const expected = previous.progress_ms + next.receivedAt - previous.receivedAt;
  const drift = next.progress_ms - expected;
  return Math.abs(drift) < 1500 ? { ...next, progress_ms: expected + 0.3 * drift } : next;
}

/** Live segments not covered yet by the saved ones. */
export function unsaved(live, saved) {
  return live.flatMap(([start, end, chord]) => {
    let from = start;
    for (const [s, e] of saved) if (from >= s && from < e) from = e; // saved ones are in order
    return from < end ? [[from, end, chord]] : [];
  });
}

const DIATONIC = { major: [0, 5, 7, 14, 16, 21], minor: [12, 17, 19, 3, 8, 10, 7] };
const inKey = (tonic, mode) => new Set(DIATONIC[mode].map(c => (c + tonic) % 12 + (c >= 12 ? 12 : 0)));

/** A key that fits the heard chords clearly better than the current one, or null. */
export function suggestKey(segments, current) {
  const time = new Array(24).fill(0);
  for (const [start, end, chord] of segments) if (chord < 24) time[chord] += end - start;
  const total = time.reduce((a, b) => a + b, 0);
  if (total < 20_000 || time.filter(t => t > total * 0.05).length < 3) return null;
  const fit = (tonic, mode) => [...inKey(tonic, mode)].reduce((sum, c) => sum + time[c], 0) / total;
  let best = null;
  for (const mode of ['major', 'minor']) for (let tonic = 0; tonic < 12; tonic++) {
    const f = fit(tonic, mode);
    // Time on the home chord decides between keys that share their chords.
    const score = f + 0.3 * time[tonic + (mode === 'minor' ? 12 : 0)] / total;
    if (!best || score > best.score) best = { tonic, mode, fit: f, score };
  }
  const now = current.tonic === null ? 0 : fit(current.tonic, current.mode);
  return best.fit >= 0.75 && best.fit - now > 0.2 ? { tonic: best.tonic, mode: best.mode } : null;
}
