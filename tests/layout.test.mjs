import test from 'node:test';
import assert from 'node:assert/strict';
import { phoneGap, phoneLayout, screenScale, shapePosition, stringGap } from '../web/layout.js';

test('the page grows with the screen, limited by its tighter side', () => {
  assert.equal(screenScale(1440, 900), 1);
  assert.equal(screenScale(2880, 1800), 2);
  assert.equal(screenScale(3440, 1440), 1.6);
});
test('it shrinks only while text stays readable', () => {
  assert.equal(screenScale(1366, 768).toFixed(2), '0.85');
  assert.equal(screenScale(1100, 620), 0.85);
});
test('small screens keep the normal layout', () => {
  assert.equal(screenScale(390, 844), null);
  assert.equal(screenScale(1400, 500), null);
});
test('strings spread to fill the neck, within reason', () => {
  assert.equal(stringGap(1200, 72 + 5 * 40), 40);
  assert.equal(stringGap(2400, 2 * (72 + 5 * 40)), 40);
  assert.equal(stringGap(1200, 100), 28);
  assert.equal(stringGap(1200, 2000), 56);
});
test('the chord shape opens over the highest frets, away from the notes in use', () => {
  const box = { width: 240, height: 280 }, neck = { top: 430, right: 1387 }, near = { top: 780, bottom: 880, left: 400 };
  assert.deepEqual(shapePosition(near, box, neck, { width: 1440, height: 900 }), { left: 1147, top: 430 });
});
test('it opens next to the click when the neck is narrow or out of view', () => {
  const box = { width: 240, height: 280 }, near = { top: 300, bottom: 400, left: 100 };
  assert.deepEqual(shapePosition(near, box, { top: 100, right: 380 }, { width: 390, height: 844 }), { left: 100, top: 408 });
  assert.deepEqual(shapePosition(near, box, { top: -200, right: 1387 }, { width: 1440, height: 900 }), { left: 100, top: 408 });
  assert.deepEqual(shapePosition({ top: 700, bottom: 800, left: 380 }, box, { top: 1, right: 380 }, { width: 390, height: 844 }), { left: 142, top: 412 });
});
test('phones get their own full screen, upright or on their side', () => {
  assert.equal(phoneLayout(390, 844), 'portrait');
  assert.equal(phoneLayout(360, 600), 'portrait');
  assert.equal(phoneLayout(844, 390), 'landscape');
  assert.equal(phoneLayout(667, 320), 'landscape');
  assert.equal(phoneLayout(1440, 900), null);
  assert.equal(phoneLayout(320, 400), null);
});
test('on a phone the neck fills the height and scrolls sideways', () => {
  assert.equal(phoneGap(210), 36);
  assert.equal(phoneGap(100), 28);
  assert.equal(phoneGap(600), 72);
});
