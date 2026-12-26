export function progressAt(state, now) {
  const elapsed = state.status === 'playing' ? now - state.receivedAt : 0;
  return Math.min(state.progress_ms + elapsed, state.track.duration_ms);
}

export function formatTime(ms) {
  const seconds = Math.floor(ms / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

export function nextPoll(state, now, hidden) {
  if (state?.status === 'limited') return Math.max(1_000, state.retry_after * 1000);
  if (hidden) return 30_000;
  if (state?.status !== 'playing') return 5_000;
  // 500 ms of margin so Spotify has already moved to the next track.
  const untilEnd = state.track.duration_ms - progressAt(state, now) + 500;
  return Math.max(1_000, Math.min(5_000, untilEnd));
}
