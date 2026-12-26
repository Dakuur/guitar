# Phase 1: key and scale of the current song

## Goal
See in the browser the song playing on Spotify, its key, and the scale on the fretboard.

## Parts
- `app/spotify.py`: PKCE login (no client secret), token refresh and current song. Respects `Retry-After`.
- `app/keys.py`: key, mode and BPM from ReccoBeats. A manual correction always wins.
- `app/store.py`: SQLite in `data/`, with tokens and keys.
- `app/main.py`: API and static files.
- `web/theory.js`: scales, note names, chords and positions. No DOM.
- `web/clock.js`: current position between two requests.
- `web/app.js` and `web/fretboard.js`: interface.

## Behaviour
- The page asks every 5 s (30 s in a hidden tab) and works out the position in between.
- Without a key the fretboard stays empty and asks for one. It never makes one up.
- The chords listed are those of the scale, not the ones playing at that moment.
- Without Spotify, the page still lets you explore any key.

## Security
It only listens on 127.0.0.1 and rejects any other `Host`. It has no login of its own, so it must not be exposed to the internet before phase 4.

## Out of scope
Live chords from the PC's audio, lessons, riffs and licks, Raspberry Pi deployment.
