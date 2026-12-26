// Guesses the chords ahead from what has already repeated in the song.
const GLITCH_MS = 700;      // shorter chords are detection noise
const HORIZON_MS = 15_000;
const MAX_CONTEXT = 12;     // chords of history compared
const MIN_CONTEXT = 2;      // one matching chord says too little
const MIN_SHARE = 0.5;      // of the past that must agree on the next chord
const MIN_CONFIDENCE = 0.3;
const NONE = 24;

/** Runs of consecutive chords, without glitches and with major/minor doubts joined. */
function clean(segments, now) {
  const runs = [];
  let run = null;
  for (const [start, end, chord] of segments) {
    const last = run?.at(-1);
    if (chord === NONE || !last || start - last.end > GLITCH_MS) {
      if (chord === NONE && end - start < GLITCH_MS && last) { last.end = end; continue; }
      run = null;
      if (chord === NONE) continue;
      runs.push(run = []);
    }
    const current = start <= now && end >= now;
    const previous = run.at(-1);
    if (previous && end - start < GLITCH_MS && !current) { previous.end = end; continue; }
    if (previous && previous.chord % 12 === chord % 12) {
      if (end - start > previous.longest) { previous.longest = end - start; previous.chord = chord; }
      previous.end = end;
    } else {
      run.push({ start, end, chord, longest: end - start });
    }
  }
  return runs;
}

/** Earlier places where the song did the same, weighted by how long the match is. */
function matches(runs, context, skip) {
  const found = [];
  for (const run of runs) run.forEach((place, i) => {
    if (place === skip || i === run.length - 1) return;
    let length = 0;
    while (length < MAX_CONTEXT && length <= i && length < context.length
      && run[i - length].chord % 12 === context.at(-1 - length).chord % 12) length++;
    if (length >= MIN_CONTEXT) found.push({ place, next: run[i + 1], weight: length ** 2 });
  });
  return found;
}

function median(values) {
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.floor(sorted.length / 2)];
}

/** Likely chords after `now` as [start, end, chord, confidence]; empty when nothing fits. */
export function predict(segments, now) {
  const runs = clean(segments, now);
  const run = runs.find(r => r.some(c => c.start <= now && c.end + GLITCH_MS >= now));
  if (!run) return [];
  const index = run.findLastIndex(c => c.start <= now);
  const current = run[index];
  const context = run.slice(0, index + 1);
  const known = segments.find(([start]) => start > now)?.[0] ?? Infinity;

  const queue = [];
  let at = null, confidence = 1;
  while (at === null || at < now + HORIZON_MS) {
    const past = matches(runs, context, current);
    if (!past.length) break;
    // Finished places only: the current chord has no final length yet.
    if (at === null) {
      const usual = median(past.map(m => m.place.end - m.place.start));
      if (now - current.start > usual * 1.75 + 500) return [];
      at = Math.max(current.start + usual, now + 200);
    } else {
      const last = queue.at(-1);
      at = last[1] = last[0] + median(past.map(m => m.place.end - m.place.start));
    }
    const votes = new Map();
    let total = 0;
    for (const { next, weight } of past) {
      total += weight;
      votes.set(next.chord, (votes.get(next.chord) ?? 0) + weight);
    }
    const [chord, weight] = [...votes].reduce((a, b) => (b[1] >= a[1] ? b : a));
    confidence *= weight / total;
    if (weight / total < MIN_SHARE || confidence < MIN_CONFIDENCE) break;
    const lengths = past.filter(m => m.next.chord === chord && m.next !== current).map(m => m.next.end - m.next.start);
    const length = lengths.length ? median(lengths) : current.end - current.start;
    queue.push([at, at + length, chord, confidence]);
    context.push({ chord });
  }
  return queue.filter(([start]) => start < known).map(([start, end, ...rest]) => [start, Math.min(end, known), ...rest]);
}
