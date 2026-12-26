import test from 'node:test';
import assert from 'node:assert/strict';
import { drawNeck } from '../web/fretboard.js';
import { TUNINGS, pretty } from '../web/theory.js';

const draw = notes => { const element = {}; drawNeck(element, TUNINGS.standard.notes, notes, 'Neck'); return element.innerHTML; };

test('notes outside the chord are dots without a label', () => {
  const svg = draw([{ pc: 0, text: 'R', tone: 'root' }, { pc: 2, text: '2', tone: 'other', dim: true }]);
  assert.match(svg, />R<\/text>/);
  assert.match(svg, /class="note t-other dim"><circle/);
  assert.doesNotMatch(svg, />2<\/text>/);
});
test('an inlay is left out when a note is right next to it', () => {
  const inlays = svg => svg.match(/class="inlay"/g)?.length ?? 0;
  assert.equal(inlays(draw([])), 10);
  // C is on the third string at frets 5 and 17, next to those inlays, and on the fourth at 10 and 22.
  assert.equal(inlays(draw([{ pc: 0, text: 'R', tone: 'root' }])), 8);
  assert.equal(inlays(draw([{ pc: 0, text: 'R', tone: 'root', dim: true }])), 8);
});
test('accidentals are shown with their real signs', () => {
  assert.equal(pretty('Bbm7b5'), 'B♭m7♭5');
  assert.equal(pretty('F#maj7'), 'F♯maj7');
  assert.equal(pretty('bVII'), '♭VII');
});
