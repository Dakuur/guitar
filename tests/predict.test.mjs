import test from 'node:test';
import assert from 'node:assert/strict';
import { predict } from '../web/predict.js';

const [C, D, E, F, G, A, Am] = [0, 2, 4, 5, 7, 9, 21];
/** Two seconds per chord unless given as [chord, ms]. */
const play = (...chords) => {
  let at = 0;
  return chords.map(c => {
    const [chord, ms] = Array.isArray(c) ? c : [c, 2000];
    return [at, at += ms, chord];
  });
};
const next = (history, now = history.at(-1)[1] - 1000) => predict(history, now);
const names = queue => queue.map(q => q[2]);

test('says nothing the first time around', () => {
  assert.deepEqual(next(play(Am, F, C, G)), []);
});
test('one repeated chord is not a loop yet', () => {
  assert.deepEqual(next(play(Am, F, C, G, Am)), []);
});
test('continues a loop once it starts again', () => {
  const queue = next(play(Am, F, C, G, Am, F));
  assert.deepEqual(names(queue).slice(0, 5), [C, G, Am, F, C]);
  assert.deepEqual(queue[0].slice(0, 2), [12_000, 14_000]);
  assert.deepEqual(queue[1].slice(0, 2), [14_000, 16_000]);
});
test('keeps the length of each chord', () => {
  const queue = next(play([Am, 4000], [F, 1000], [C, 3000], [Am, 4000], [F, 1000]), 12_500);
  assert.deepEqual(queue.slice(0, 2).map(([s, e]) => [s, e]), [[13_000, 16_000], [16_000, 20_000]]);
});
test('an unexpected chord cancels the queue', () => {
  assert.deepEqual(next(play(Am, F, C, G, Am, F, D)), []);
});
test('a change that happened once is expected when it comes back', () => {
  const queue = next(play(Am, F, C, G, Am, F, D, E, Am, F, C, G, Am, F, D));
  assert.equal(queue[0][2], E);
});
test('longer matching history decides between two continuations', () => {
  // After C G Am F comes D; after E Am F comes C.
  const queue = next(play(E, Am, F, C, G, Am, F, D, E, Am, F, C, G, Am, F));
  assert.equal(queue[0][2], D);
});
test('brief glitches and major/minor doubts do not break the loop', () => {
  const queue = next(play(Am, F, [D, 300], C, G, A, F));
  assert.deepEqual(names(queue).slice(0, 2), [C, G]);
});
test('the queue waits when a chord lasts a little longer', () => {
  const history = play(Am, F, C, G, Am, [F, 2600]);
  const [start, end, chord] = predict(history, 12_600)[0];
  assert.equal(chord, C);
  assert.ok(start >= 12_600 && start < 13_000 && end > start);
});
test('and gives up when it lasts far longer', () => {
  assert.deepEqual(predict(play(Am, F, C, G, Am, [F, 6000]), 16_000), []);
});
test('does not cover chords that are already known', () => {
  const history = [...play(Am, F, C, G, Am, F), [15_000, 17_000, E]];
  const queue = predict(history, 11_000);
  assert.ok(queue.length && queue.every(([, end]) => end <= 15_000));
});
test('silence and unheard gaps are not part of a loop', () => {
  const history = [[0, 2000, Am], [2000, 4000, F], [30_000, 32_000, C], [32_000, 34_000, Am], [34_000, 36_000, F]];
  assert.deepEqual(predict(history, 35_000), []);
  assert.deepEqual(predict([], 0), []);
  assert.deepEqual(predict(play(Am, F, 24), 5_000), []);
});
test('confidence falls along the queue when history disagrees', () => {
  const queue = next(play(Am, F, C, G, Am, F, C, G, Am, F, D, G, Am, F));
  assert.ok(queue.every(q => q[3] > 0 && q[3] <= 1));
  assert.ok(queue.at(-1)[3] <= queue[0][3]);
});
