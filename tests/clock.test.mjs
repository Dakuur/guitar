import test from 'node:test';
import assert from 'node:assert/strict';
import { progressAt, formatTime, nextPoll } from '../web/clock.js';

const now = { status: 'playing', progress_ms: 10_000, track: { duration_ms: 20_000 }, receivedAt: 1_000 };

test('advances while playing', () => assert.equal(progressAt(now, 3_500), 12_500));
test('stays put while paused', () => assert.equal(progressAt({ ...now, status: 'paused' }, 9_000), 10_000));
test('never passes the end', () => assert.equal(progressAt(now, 99_000), 20_000));
test('formats minutes and seconds', () => {
  assert.equal(formatTime(65_900), '1:05');
  assert.equal(formatTime(0), '0:00');
});
test('polls every five seconds', () => assert.equal(nextPoll(now, 1_000, false), 5_000));
test('polls right after the track ends', () => assert.equal(nextPoll(now, 9_000, false), 2_500));
test('slows down in a hidden tab', () => assert.equal(nextPoll(now, 1_000, true), 30_000));
test('waits as long as Spotify asks', () => {
  assert.equal(nextPoll({ status: 'limited', retry_after: 40 }, 0, false), 40_000);
});
test('never polls faster than once a second', () => {
  assert.equal(nextPoll({ ...now, progress_ms: 20_000 }, 1_000, false), 1_000);
  assert.equal(nextPoll({ status: 'limited', retry_after: 0 }, 0, false), 1_000);
});
