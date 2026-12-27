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

/** Where to open the chord shape: over the high frets, which repeat the lower ones, or next to the click. */
export function shapePosition(near, box, neck, view) {
  if (view.width >= 1000 && neck.top >= 0 && neck.top + box.height + 8 <= view.height) {
    return { left: neck.right - box.width, top: neck.top };
  }
  const below = near.bottom + 8;
  const top = below + box.height <= view.height ? below : near.top - box.height - 8;
  const inside = (value, size, limit) => Math.max(8, Math.min(value, limit - size - 8));
  return { left: inside(near.left, box.width, view.width), top: inside(top, box.height, view.height) };
}

/** Full screen on what is too small for the scaled page: 'portrait', 'landscape' or null. */
export function phoneLayout(width, height) {
  if (screenScale(width, height) !== null) return null;
  if (height >= width) return height >= 560 ? 'portrait' : null;
  return height >= 300 ? 'landscape' : null;
}

/** Space between strings for a neck drawn 1000 pixels wide that fills the height. */
export const phoneGap = height => Math.max(28, Math.min(72, (height * NECK_WIDTH / 1000 - NECK_MARGINS) / 5));
