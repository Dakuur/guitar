# Phase 2: live chords

## Goal
See the chord playing on Spotify and, from the second listen on, the ones ahead.

## Decisions
- Audio comes from Windows per-process capture (Spotify desktop only). It is never saved and only passes through memory.
- How well each chord fits each moment is saved per song and averaged over listens. The chords are decided over the whole song, so more listens refine them.
- 24 chords: major and minor. Sevenths cannot be told apart reliably.
- The key of the song breaks ties, for example in power chords. It does not prevent detecting chords outside the key.
- When the chords fit another key clearly better, the page suggests it. It never overrides a manual key.
- It is off until switched on, and stops by itself if no tab asks for 90 s.

## Parts
- `app/capture.py`: Spotify's audio on Windows. No music logic.
- `app/chords.py`: from samples to chords. No network or disk.
- `app/listener.py`: joins audio, song position and storage.
- `web/timeline.js`: chord at a given moment, clock smoothing and key suggestion.

## Timing errors
What is detected stays pending until the next answer from Spotify confirms the same song without jumps. After a seek or a change of song it is dropped, so a song never ends up with another song's chords.

## Raspberry Pi (phase 4)
The Pi cannot hear the PC. `capture`, `chords` and `listener` will run on the PC and send the chords to the Pi.
