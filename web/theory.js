const LETTERS = ['C', 'D', 'E', 'F', 'G', 'A', 'B'];
const NATURAL = [0, 2, 4, 5, 7, 9, 11];
const SIMPLE = ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'G#', 'A', 'Bb', 'B'];
const KEY_NAMES = {
  major: ['C', 'Db', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B'],
  minor: ['C', 'C#', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'G#', 'A', 'Bb', 'B'],
};

const scale = (label, mode, degrees, parent) => ({ label, mode, degrees: degrees.split(' '), parent });
/** Names and degrees as shown on screen. */
export const pretty = text => text.replaceAll('b', '♭').replaceAll('#', '♯');

export const SCALES = {
  minor: scale('Natural minor', 'minor', '1 2 b3 4 5 b6 b7'),
  minorPentatonic: scale('Minor pentatonic', 'minor', '1 b3 4 5 b7', 'minor'),
  blues: scale('Blues', 'minor', '1 b3 4 b5 5 b7', 'minor'),
  dorian: scale('Dorian', 'minor', '1 2 b3 4 5 6 b7'),
  phrygian: scale('Phrygian', 'minor', '1 b2 b3 4 5 b6 b7'),
  harmonicMinor: scale('Harmonic minor', 'minor', '1 2 b3 4 5 b6 7'),
  major: scale('Major', 'major', '1 2 3 4 5 6 7'),
  majorPentatonic: scale('Major pentatonic', 'major', '1 2 3 5 6', 'major'),
  majorBlues: scale('Major blues', 'major', '1 2 b3 3 5 6', 'major'),
  mixolydian: scale('Mixolydian', 'major', '1 2 3 4 5 6 b7'),
  lydian: scale('Lydian', 'major', '1 2 3 #4 5 6 7'),
};

// Strings from high to low, as they are drawn in tablature.
export const TUNINGS = {
  standard: { label: 'Standard', notes: [4, 11, 7, 2, 9, 4] },
  halfDown: { label: 'Half step down', notes: [3, 10, 6, 1, 8, 3] },
  dropD: { label: 'Drop D', notes: [4, 11, 7, 2, 9, 2] },
};

const mod = n => ((n % 12) + 12) % 12;
const number = degree => Number(degree.replace(/\D/g, ''));
const accidental = degree => (degree.match(/#/g) || []).length - (degree.match(/b/g) || []).length;
const semitones = degree => NATURAL[number(degree) - 1] + accidental(degree);

export const scalesFor = mode => Object.keys(SCALES).filter(id => SCALES[id].mode === mode);
export const keyName = (pc, mode) => KEY_NAMES[mode][pc];

function spell(tonic, degree, pc) {
  const letter = (LETTERS.indexOf(tonic[0]) + number(degree) - 1) % 7;
  const shift = mod(pc - NATURAL[letter] + 6) - 6;
  if (Math.abs(shift) > 1) return SIMPLE[pc];
  return LETTERS[letter] + (shift === 1 ? '#' : shift === -1 ? 'b' : '');
}

export function scaleNotes(tonicPc, scaleId) {
  const { mode, degrees } = SCALES[scaleId];
  const tonic = keyName(tonicPc, mode);
  return degrees.map(degree => {
    const pc = mod(tonicPc + semitones(degree));
    return { pc, degree, name: spell(tonic, degree, pc) };
  });
}

const QUALITIES = {
  '4,7,11': 'maj7', '4,7,10': '7', '3,7,10': 'm7', '3,7,11': 'm(maj7)',
  '3,6,10': 'm7b5', '3,6,9': 'dim7', '4,8,11': 'maj7#5',
};
const TONE_LABELS = { 3: 'b3', 4: '3', 6: 'b5', 7: '5', 8: '#5', 9: 'bb7', 10: 'b7', 11: '7' };
const ROMAN = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII'];

export function scaleChords(tonicPc, scaleId) {
  const notes = scaleNotes(tonicPc, SCALES[scaleId].parent ?? scaleId);
  return notes.map((root, i) => {
    const stack = [0, 2, 4, 6].map(step => notes[(i + step) % 7]);
    const intervals = stack.slice(1).map(n => mod(n.pc - root.pc));
    const [third, fifth] = intervals;
    const numeral = third === 3 ? ROMAN[i].toLowerCase() : ROMAN[i];
    const mark = fifth === 6 ? '°' : fifth === 8 ? '+' : '';
    return {
      name: root.name + QUALITIES[intervals],
      quality: QUALITIES[intervals],
      roman: root.degree.replace(/\d/g, '') + numeral + mark,
      tones: stack.map((n, k) => ({ pc: n.pc, name: n.name, label: k ? TONE_LABELS[intervals[k - 1]] : 'R' })),
    };
  });
}

export function positions(tuning, frets, pcs) {
  const wanted = new Set(pcs);
  return tuning.flatMap((open, string) =>
    Array.from({ length: frets + 1 }, (_, fret) => ({ string, fret, pc: mod(open + fret) }))
      .filter(p => wanted.has(p.pc)));
}

/** A detected chord: 0-11 major, 12-23 minor, 24 none. Spelled like the key when it is known. */
export function nameChord(chord, tonicPc, mode) {
  if (chord === 24) return null;
  const root = chord % 12, minor = chord >= 12;
  const inKey = tonicPc === null ? null : scaleNotes(tonicPc, mode).find(n => n.pc === root);
  const rootName = inKey?.name ?? SIMPLE[root];
  const tones = ['1', minor ? 'b3' : '3', '5'].map(degree => {
    const pc = mod(root + semitones(degree));
    return { pc, name: spell(rootName, degree, pc), label: degree === '1' ? 'R' : degree };
  });
  const quality = minor ? 'm' : '';
  return { name: rootName + quality, quality, tones };
}
