import { NECK_MARGINS, NECK_WIDTH } from './layout.js';
import { positions } from './theory.js';

const FRETS = 22, TOP = 24, OPEN = 24, NUT = 52, END = 1196;
const GAUGES = [1.2, 1.5, 1.9, 2.6, 3.2, 3.9];
const real = n => (1 - 2 ** (-n / 12)) / (1 - 2 ** (-FRETS / 12));
// Halfway between even and real spacing: looks like a neck, but high frets still fit a note.
const wire = n => NUT + (END - NUT) * (n / FRETS + real(n)) / 2;
const middle = n => n ? (wire(n - 1) + wire(n)) / 2 : OPEN;

function board(gap, covered) {
  const BOTTOM = TOP + gap * 5;
  const inlays = [3, 5, 7, 9, 12, 15, 17, 19, 21].flatMap(f =>
    (f === 12 ? [1, 3] : [2]).filter(s => !covered(s, f) && !covered(s + 1, f)).map(s => TOP + gap * (s + 0.5)).map(y => `<circle class="inlay" cx="${middle(f)}" cy="${y}" r="7" fill="#d9d4c6" opacity=".45"/>`));
  const wires = Array.from({ length: FRETS }, (_, i) =>
    `<rect x="${wire(i + 1) - 1.5}" y="6" width="3" height="${BOTTOM + 12}" fill="url(#nickel)"/>`);
  const strings = GAUGES.map((g, s) =>
    `<rect x="${NUT}" y="${TOP + gap * s - g / 2}" width="${END - NUT}" height="${g}" fill="${s < 3 ? '#c9c9c6' : '#a99b80'}"/>`);
  const numbers = [3, 5, 7, 9, 12, 15, 17, 19, 21].map(f => `<text class="num" x="${middle(f)}" y="${BOTTOM + 36}">${f}</text>`);
  return `<defs>
    <linearGradient id="wood" x2="0" y2="1"><stop stop-color="#3a2820"/><stop offset=".5" stop-color="#33231c"/><stop offset="1" stop-color="#271a15"/></linearGradient>
    <linearGradient id="nickel"><stop stop-color="#77756f"/><stop offset=".5" stop-color="#c4c2bb"/><stop offset="1" stop-color="#77756f"/></linearGradient>
    <filter id="grain" x="0" y="0" width="1" height="1"><feTurbulence type="fractalNoise" baseFrequency=".006 .35" numOctaves="3" seed="4"/><feColorMatrix values="0 0 0 0 .05  0 0 0 0 .03  0 0 0 0 .02  .9 0 0 0 -.25"/></filter>
  </defs>
  <rect x="${NUT}" y="6" width="${END - NUT}" height="${BOTTOM + 12}" fill="url(#wood)"/>
  <rect x="${NUT}" y="6" width="${END - NUT}" height="${BOTTOM + 12}" filter="url(#grain)"/>
  ${inlays.join('')}${wires.join('')}${strings.join('')}
  <rect x="${NUT - 6}" y="4" width="7" height="${BOTTOM + 16}" rx="1.5" fill="#e6dfcf"/>${numbers.join('')}`;
}

/** notes: [{ pc, text, tone, dim }] */
export function drawNeck(element, tuning, notes, description, gap = 36) {
  const byPc = new Map(notes.map(n => [n.pc, n]));
  const places = positions(tuning, FRETS, byPc.keys());
  const taken = new Set(places.map(p => `${p.string},${p.fret}`));
  const dots = places.map(({ string, fret, pc }) => {
    const n = byPc.get(pc);
    // Dots only: a scale degree here would read as part of the chord.
    if (n.dim) return `<g class="note t-${n.tone} dim"><circle cx="${middle(fret)}" cy="${TOP + gap * string}" r="5"/></g>`;
    return `<g class="note t-${n.tone}"><circle cx="${middle(fret)}" cy="${TOP + gap * string}" r="13"/>` +
      `<text x="${middle(fret)}" y="${TOP + gap * string}">${n.text}</text></g>`;
  });
  element.innerHTML = `<svg viewBox="0 0 ${NECK_WIDTH} ${NECK_MARGINS + gap * 5}" role="img" aria-label="${description}">${board(gap, (string, fret) => taken.has(`${string},${fret}`))}${dots.join('')}</svg>`;
}
