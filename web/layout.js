// Full screen is designed for 1440 × 900 and scaled to the real screen.
const WIDTH = 1440, HEIGHT = 900;
const MIN_SCALE = 0.85;

/** Scale that makes the page fit, or null when the screen is too small for it. */
export function screenScale(width, height) {
  if (width < 1000 || height < 600) return null;
  return Math.max(MIN_SCALE, Math.min(width / WIDTH, height / HEIGHT));
}

export const NECK_WIDTH = 1200;
export const NECK_MARGINS = 72; // above the first string and below the last, with the fret numbers

/** Space between strings, in drawing units, for a neck that fills a box. */
export function stringGap(width, height) {
  return Math.max(28, Math.min(56, (height / width * NECK_WIDTH - NECK_MARGINS) / 5));
}
