import test from 'node:test';
import assert from 'node:assert/strict';
import { shapeFor } from '../web/shapes.js';
import { TUNINGS, scaleChords, nameChord } from '../web/theory.js';

const INTERVALS = {
  '': [0, 4, 7], m: [0, 3, 7], 7: [0, 4, 7, 10], maj7: [0, 4, 7, 11], m7: [0, 3, 7, 10],
  'm(maj7)': [0, 3, 7, 11], m7b5: [0, 3, 6, 10], dim7: [0, 3, 6, 9], 'maj7#5': [0, 4, 8, 11],
};
const all = Object.keys(TUNINGS).flatMap(tuning => Object.keys(INTERVALS).flatMap(quality =>
  Array.from({ length: 12 }, (_, root) => ({ tuning, quality, root, shape: shapeFor(root, quality, tuning) }))));
const label = s => `${s.root} ${s.quality} ${s.tuning} ${s.shape.frets}`;

test('every shape sounds exactly its chord, with the root in the bass', () => {
  for (const s of all) {
    const open = [...TUNINGS[s.tuning].notes].reverse();
    const heard = s.shape.frets.flatMap((f, i) => (f === null ? [] : [(open[i] + f - s.root + 24) % 12]));
    const chord = INTERVALS[s.quality];
    assert.equal(heard[0], 0, label(s));
    assert.ok(heard.every(n => chord.includes(n)), label(s));
    assert.ok(chord.every((n, i) => i === 2 || heard.includes(n)), label(s)); // the fifth may be left out
  }
});
test('every shape can be played with one hand', () => {
  for (const s of all) {
    const pressed = s.shape.frets.filter(f => f > 0);
    assert.ok(Math.max(...pressed) - Math.min(...pressed) <= 3, label(s));
    assert.ok(Math.max(...pressed) <= 15, label(s));
    s.shape.frets.forEach((f, i) => assert.equal(s.shape.fingers[i] > 0, f > 0, label(s)));
    assert.ok(Math.max(...s.shape.fingers) <= 4, label(s));
    const used = s.shape.fingers.filter(f => f > (s.shape.barre ? 1 : 0));
    assert.equal(new Set(used).size, used.length, label(s));
  }
});
test('common chords use the shapes everyone learns first', () => {
  const x = null;
  assert.deepEqual(shapeFor(0, '', 'standard').frets, [x, 3, 2, 0, 1, 0]);
  assert.deepEqual(shapeFor(9, 'm', 'standard').frets, [x, 0, 2, 2, 1, 0]);
  assert.deepEqual(shapeFor(7, '', 'standard').frets, [3, 2, 0, 0, 0, 3]);
  assert.deepEqual(shapeFor(2, 'm', 'standard').fingers, [0, 0, 0, 2, 3, 1]);
});
test('F is a barre chord', () => {
  const f = shapeFor(5, '', 'standard');
  assert.deepEqual(f.frets, [1, 3, 3, 2, 1, 1]);
  assert.deepEqual(f.fingers, [1, 3, 4, 2, 1, 1]);
  assert.equal(f.barre, 1);
});
test('half a step down, the shape moves up a fret', () => {
  assert.deepEqual(shapeFor(3, '', 'halfDown').frets, shapeFor(4, '', 'standard').frets);
});
test('chords know their quality', () => {
  assert.deepEqual(scaleChords(9, 'minor').map(c => c.quality), ['m7', 'm7b5', 'maj7', 'm7', 'm7', 'maj7', '7']);
  assert.equal(nameChord(21, 9, 'minor').quality, 'm');
  assert.equal(nameChord(0, 9, 'minor').quality, '');
});
test('drop D keeps low positions when the hand can reach the sixth string', () => {
  assert.deepEqual(shapeFor(7, '', 'dropD').frets, [5, 2, 0, 0, 0, 3]);
  assert.deepEqual(shapeFor(4, 'm', 'dropD').frets, [2, 2, 2, 0, 0, 0]);
  assert.deepEqual(shapeFor(5, '', 'dropD').frets, [null, 8, 10, 10, 10, 8]);
});
