// One way to play each chord. Strings go from low to high; null is not played.
import { pretty } from './theory.js';

const x = null;

const OPEN = {
  '0': [x, 3, 2, 0, 1, 0], '0 7': [x, 3, 2, 3, 1, 0], '0 maj7': [x, 3, 2, 0, 0, 0],
  '2': [x, x, 0, 2, 3, 2], '2 m': [x, x, 0, 2, 3, 1], '2 7': [x, x, 0, 2, 1, 2], '2 maj7': [x, x, 0, 2, 2, 2],
  '2 m7': [x, x, 0, 2, 1, 1], '2 m7b5': [x, x, 0, 1, 1, 1], '2 dim7': [x, x, 0, 1, 0, 1],
  '4 maj7': [0, 2, 1, 1, 0, 0],
  '7': [3, 2, 0, 0, 0, 3], '7 7': [3, 2, 0, 0, 0, 1], '7 maj7': [3, 2, 0, 0, 0, 2],
  '11 7': [x, 2, 1, 2, 0, 2],
};

// Movable shapes, as frets from the root.
const ROOT_ON_6TH = {
  '': [0, 2, 2, 1, 0, 0], m: [0, 2, 2, 0, 0, 0], 7: [0, 2, 0, 1, 0, 0], maj7: [0, x, 1, 1, 0, x], m7: [0, 2, 0, 0, 0, 0],
  'm(maj7)': [0, 2, 1, 0, 0, 0], m7b5: [0, x, 0, 0, -1, x], dim7: [0, x, -1, 0, -1, x], 'maj7#5': [0, x, 1, 1, 1, x],
};
const ROOT_ON_5TH = {
  '': [x, 0, 2, 2, 2, 0], m: [x, 0, 2, 2, 1, 0], 7: [x, 0, 2, 0, 2, 0], maj7: [x, 0, 2, 1, 2, 0], m7: [x, 0, 2, 0, 1, 0],
  'm(maj7)': [x, 0, 2, 1, 1, 0], m7b5: [x, 0, 1, 0, 1, x], dim7: [x, 0, 1, -1, 1, x], 'maj7#5': [x, 0, 3, 1, 2, x],
};
const E = 4, A = 9;

function move(shape, fret) {
  const lowest = Math.min(...shape.filter(f => f !== x));
  const at = fret + lowest < 0 ? fret + 12 : fret;
  return shape.map(f => (f === x ? x : f + at));
}

function fingering(frets) {
  const pressed = frets.flatMap((fret, string) => (fret > 0 ? [{ fret, string }] : []));
  const lowest = Math.min(...pressed.map(p => p.fret));
  const barre = pressed.length > 4 ? lowest : null;
  const fingers = frets.map(() => 0);
  let finger = barre ? 2 : 1;
  for (const { fret, string } of pressed.sort((a, b) => a.fret - b.fret || a.string - b.string)) {
    fingers[string] = fret === barre ? 1 : finger++;
  }
  return { fingers, barre };
}

/** { frets, fingers, barre } for a chord that has to sound as `root` in the given tuning. */
export function shapeFor(root, quality, tuning) {
  // With every string a semitone lower, the hand plays the chord a semitone higher.
  const played = tuning === 'halfDown' ? (root + 1) % 12 : root;
  const open = OPEN[`${played} ${quality}`.trim()];
  const on5th = move(ROOT_ON_5TH[quality], (played - A + 12) % 12);
  const on6th = move(ROOT_ON_6TH[quality], (played - E + 12) % 12);
  let frets = open ?? (Math.max(...on6th) <= Math.max(...on5th) ? on6th : on5th);
  if (tuning === 'dropD' && frets[0] !== x) {
    // The lowest string sounds a tone lower, so its note is two frets up, if the hand gets there.
    const lowered = [frets[0] + 2, ...frets.slice(1)];
    frets = playable(lowered) ? lowered : on5th;
  }
  return { frets, ...fingering(frets) };
}

function playable(frets) {
  const pressed = frets.filter(f => f > 0);
  return Math.max(...pressed) - Math.min(...pressed) <= 3 && Math.max(...fingering(frets).fingers) <= 4;
}

/** Chord box as SVG. `tones` colours each note by its role in the chord. */
export function drawShape({ frets, barre, fingers }, openNotes, tones, toneOf) {
  const highest = Math.max(...frets);
  const first = highest <= 4 ? 1 : Math.min(...frets.filter(f => f > 0));
  const X = s => 40 + s * 28, Y = f => 40 + (f - first + 0.5) * 36;
  const strings = frets.map((_, s) => `<path d="M${X(s)} 40V184" stroke="#a99b80" stroke-width="${2.6 - s * 0.3}"/>`);
  const wires = [0, 1, 2, 3, 4].map(i => `<path d="M40 ${40 + i * 36}H180" stroke="${i === 0 && first === 1 ? '#e6dfcf' : '#85858b'}" stroke-width="${i === 0 && first === 1 ? 5 : 1.5}"/>`);
  const at = barre ? frets.flatMap((f, s) => (f === barre ? [s] : [])) : [];
  const bar = barre ? `<rect x="${X(at[0]) - 11}" y="${Y(barre) - 6}" width="${X(at.at(-1)) - X(at[0]) + 22}" height="12" rx="6" fill="#cfc8ba" opacity=".45"/>` : '';
  const marks = frets.map((f, s) => {
    if (f === x) return `<text class="off" x="${X(s)}" y="22">×</text>`;
    const tone = tones.find(t => t.pc === (openNotes[s] + f) % 12);
    const name = `<text class="off" x="${X(s)}" y="204">${pretty(tone.name)}</text>`;
    const role = `t-${toneOf(tone.label)}`;
    return name + (f === 0 ? `<circle class="ring ${role}" cx="${X(s)}" cy="22" r="6"/>`
      : `<g class="note ${role}"><circle cx="${X(s)}" cy="${Y(f)}" r="12"/><text x="${X(s)}" y="${Y(f)}">${fingers[s]}</text></g>`);
  });
  const position = first > 1 ? `<text class="off" x="16" y="${Y(first)}">${first}</text>` : '';
  const spoken = frets.map(f => f ?? 'x').join(' ');
  return `<svg viewBox="0 0 208 216" role="img" aria-label="Frets from the lowest string: ${spoken}">${wires.join('')}${strings.join('')}${bar}${position}${marks.join('')}</svg>`;
}
