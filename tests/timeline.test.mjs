import test from 'node:test';
import assert from 'node:assert/strict';
import { chordAt, settle, suggestKey, unsaved } from '../web/timeline.js';
import { nameChord } from '../web/theory.js';

const segments = [[0, 1000, 9], [1000, 2000, 24], [3000, 4000, 17]];
test('finds the chord at a moment', () => {
  assert.equal(chordAt(segments, 999), 9);
  assert.equal(chordAt(segments, 3000), 17);
});
test('unheard moments are different from silence', () => {
  assert.equal(chordAt(segments, 1500), 24);
  assert.equal(chordAt(segments, 2500), null);
});
test('names chords the way the key spells them', () => {
  assert.equal(nameChord(21, 9, 'minor').name, 'Am');
  assert.equal(nameChord(10, 5, 'major').name, 'Bb');
  assert.equal(nameChord(10, 11, 'major').name, 'A#');
  assert.equal(nameChord(24, 9, 'minor'), null);
});
test('names chords without a key', () => assert.equal(nameChord(3, null, 'minor').name, 'Eb'));
test('chord tones carry their role', () => {
  assert.deepEqual(nameChord(21, 9, 'minor').tones.map(t => t.label + t.name), ['RA', 'b3C', '5E']);
  assert.deepEqual(nameChord(9, 9, 'minor').tones.map(t => t.label + t.name), ['RA', '3C#', '5E']);
});

const track = { id: 'x', duration_ms: 100_000 };
const prev = { status: 'playing', progress_ms: 10_000, track, receivedAt: 0 };
test('small corrections do not make the clock jump', () => {
  const s = settle(prev, { ...prev, progress_ms: 15_600, receivedAt: 5_000 });
  assert.ok(s.progress_ms > 15_000 && s.progress_ms < 15_300);
});
test('a seek is taken at once', () => {
  assert.equal(settle(prev, { ...prev, progress_ms: 60_000, receivedAt: 5_000 }).progress_ms, 60_000);
});
test('another song starts clean', () => {
  const next = { ...prev, track: { ...track, id: 'y' }, progress_ms: 15_600, receivedAt: 5_000 };
  assert.equal(settle(prev, next).progress_ms, 15_600);
  assert.equal(settle(null, next), next);
});

const song = (...chords) => chords.map((c, i) => [i * 8000, (i + 1) * 8000, c]);
test('suggests the key that explains the chords', () => {
  assert.deepEqual(suggestKey(song(4, 9, 13, 11, 4), { tonic: 4, mode: 'minor' }), { tonic: 4, mode: 'major' });
  assert.deepEqual(suggestKey(song(21, 5, 0, 7, 21), { tonic: null }), { tonic: 9, mode: 'minor' });
});
test('says nothing when the key already fits, relatives included', () => {
  assert.equal(suggestKey(song(21, 5, 0, 7), { tonic: 9, mode: 'minor' }), null);
  assert.equal(suggestKey(song(21, 5, 0, 7), { tonic: 0, mode: 'major' }), null);
});
test('needs enough music and enough chords to suggest', () => {
  assert.equal(suggestKey([[0, 5000, 4], [5000, 9000, 9]], { tonic: 3, mode: 'minor' }), null);
  assert.equal(suggestKey(song(4, 4, 4, 4), { tonic: 3, mode: 'minor' }), null);
});
test('live chords give way to saved ones', () => {
  assert.deepEqual(unsaved([[0, 900, 9], [900, 3000, 5]], [[0, 2000, 9]]), [[2000, 3000, 5]]);
  assert.deepEqual(unsaved([[0, 900, 9]], []), [[0, 900, 9]]);
});
test('a live chord spanning several saved ones keeps only its end', () => {
  assert.deepEqual(unsaved([[0, 5000, 9]], [[0, 2000, 9], [2000, 4600, 5]]), [[4600, 5000, 9]]);
});
