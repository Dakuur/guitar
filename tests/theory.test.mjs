import test from 'node:test';
import assert from 'node:assert/strict';
import { SCALES, scalesFor, keyName, scaleNotes, scaleChords, positions, TUNINGS } from '../web/theory.js';

const names = (pc, scale) => scaleNotes(pc, scale).map(n => n.name).join(' ');

test('A minor has no accidentals', () => assert.equal(names(9, 'minor'), 'A B C D E F G'));
test('seven-note scales use each letter once', () => {
  assert.equal(names(5, 'major'), 'F G A Bb C D E');
  assert.equal(names(6, 'major'), 'F# G# A# B C# D# E#');
  assert.equal(names(4, 'minor'), 'E F# G A B C D');
});
test('pentatonic and blues keep their degrees', () => {
  assert.deepEqual(scaleNotes(9, 'minorPentatonic').map(n => n.degree), ['1', 'b3', '4', '5', 'b7']);
  assert.equal(names(9, 'blues'), 'A C D Eb E G');
});
test('double flats fall back to a readable name', () => {
  assert.equal(names(3, 'blues'), 'Eb Gb Ab A Bb Db');
});
test('every scale starts on its root and stays within one octave', () => {
  for (const id of Object.keys(SCALES)) for (let pc = 0; pc < 12; pc++) {
    const notes = scaleNotes(pc, id);
    assert.equal(notes[0].pc, pc);
    assert.equal(new Set(notes.map(n => n.pc)).size, notes.length);
  }
});
test('key names follow common spelling', () => {
  assert.equal(keyName(10, 'major'), 'Bb');
  assert.equal(keyName(1, 'minor'), 'C#');
});
test('scales are offered by mode', () => {
  assert.ok(scalesFor('minor').includes('dorian'));
  assert.ok(!scalesFor('minor').includes('major'));
});
test('A minor chords', () => {
  const c = scaleChords(9, 'minor');
  assert.deepEqual(c.map(x => x.name), ['Am7', 'Bm7b5', 'Cmaj7', 'Dm7', 'Em7', 'Fmaj7', 'G7']);
  assert.deepEqual(c.map(x => x.roman), ['i', 'ii°', 'bIII', 'iv', 'v', 'bVI', 'bVII']);
  assert.deepEqual(c[0].tones.map(t => `${t.label}${t.name}`), ['RA', 'b3C', '5E', 'b7G']);
});
test('harmonic minor has a dominant V and a diminished vii', () => {
  assert.deepEqual(scaleChords(9, 'harmonicMinor').map(x => x.name),
    ['Am(maj7)', 'Bm7b5', 'Cmaj7#5', 'Dm7', 'E7', 'Fmaj7', 'G#dim7']);
});
test('pentatonic borrows the chords of its parent scale', () => {
  assert.deepEqual(scaleChords(9, 'minorPentatonic'), scaleChords(9, 'minor'));
});
test('positions cover the neck, high E first', () => {
  const p = positions(TUNINGS.standard.notes, 22, [9]);
  assert.deepEqual(p.filter(x => x.string === 0).map(x => x.fret), [5, 17]);
  assert.deepEqual(p.filter(x => x.string === 4).map(x => x.fret), [0, 12]);
  assert.deepEqual(p.filter(x => x.string === 5).map(x => x.fret), [5, 17]);
});
test('drop D moves only the lowest string', () => {
  const p = positions(TUNINGS.dropD.notes, 12, [2]);
  assert.deepEqual(p.filter(x => x.string === 5).map(x => x.fret), [0, 12]);
  assert.deepEqual(p.filter(x => x.string === 0).map(x => x.fret), [10]);
});
