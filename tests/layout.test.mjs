import test from 'node:test';
import assert from 'node:assert/strict';
import { screenScale, stringGap } from '../web/layout.js';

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
