# How it works

![Connection diagram](img/architecture.png)

## 1. Which song is playing

The browser asks the server every 5 seconds, and the server asks Spotify. In between, the browser works out the position by itself. Small differences are corrected gradually and real seeks are applied at once.

Login uses OAuth with PKCE, so there is no Client Secret. Each browser gets its own session, with its own access to Spotify, for 90 days or until it signs out. The session cookie cannot be read from the page, and the database only keeps a hash of it. Without a session the server gives out no data. If Spotify asks to wait, it is not contacted again until that time has passed.

Code: `app/spotify.py`, `web/clock.js`, `web/timeline.js`

## 2. Key and scale

ReccoBeats gives the key and BPM from the song's ID, and the answer is saved. If it does not know the song, the page says so instead of making up a key. A manual correction always wins.

Notes, chords and their positions are worked out in the browser. Every seven-note scale uses each letter once: F major has Bb, not A#.

Code: `app/keys.py`, `web/theory.js`, `web/fretboard.js`

## 3. Capturing the audio

Windows can copy the audio of a single process (WASAPI process loopback). The server asks for Spotify's, so Discord, games and the microphone stay out. The headphones keep playing as usual.

Samples pass through memory and are discarded. They are not written to disk and never leave the PC.

Code: `app/capture.py`

## 4. From sound to chord

1. Every 0.2 s, a 0.74 s window is analysed with a Fourier transform.
2. The energy is spread over the 12 notes, with the bass measured separately.
3. The result is compared with 24 templates: 12 major and 12 minor chords.
4. The key gives a small push to the chords that belong to it. This helps with power chords, which have no third, and does not prevent detecting chords outside the key.
5. A Viterbi algorithm picks the most plausible sequence over the whole song. Changing chord takes evidence, and it takes more to swap major and minor on the same root or to leave the key.
6. The live chord uses the same idea with less patience: it changes once the new chord is clearly ahead.

Code: `app/chords.py`

## 5. Every chord at its moment

What is detected waits for the next answer from Spotify. If the position matches, it is saved to that song's timeline. After a seek, a pause or a change of song it is dropped, so a song does not end up with another song's chords.

What is stored is how well each chord fits each moment, averaged over every listen. New listens add evidence instead of replacing the old result, and correcting the key decides the chords again.

On the next listen that timeline already exists, which is why the chords ahead are visible.

Code: `app/listener.py`

## 6. Guessing the chords ahead

Songs repeat themselves, so the page guesses what comes next while a song plays for the first time. It compares the last chords with everything heard so far. If the same sequence appeared before, whatever followed it is shown ahead as dashed blocks, fainter when the past disagrees.

An unexpected chord cancels the queue. That turn is now part of what was heard, so when the song gets there the same way again, it is expected. Longer matching sequences count more, which is how a verse and a chorus that share chords can lead to different places.

Chords already known from an earlier listen always win over guesses.

Code: `web/predict.js`

## 7. How to play a chord

Selecting a chord opens its shape: an open position when there is a common one, otherwise a movable shape with the root on the sixth or fifth string. It follows the chosen tuning. In drop D it moves the note on the lowest string two frets up, or leaves that string out if the hand cannot reach, and half a step down it moves the shape up a fret. The tests check the notes every shape produces.

The shape opens over the highest frets, so the notes you are about to play stay in view. While a chord is shown, the other notes of the scale are plain dots: their degrees belong to the scale, not to the chord.

Code: `web/shapes.js`

## 8. Full screen

The page is laid out for 1440 × 900 and scaled to the real screen, so everything fits without scrolling. The neck takes the space that is left by spreading its strings. Phones have their own layout, upright or on their side: the page stays still and the neck scrolls sideways. iPhones do not let a page take the whole screen, so there it fills the browser instead. The cover behind is darkened so that text stays readable over bright artwork.

Code: `web/layout.js`

## What is saved

In `data/guitar.db`, outside git: the Spotify session, the keys, and the chords with their times and evidence.

## Phases

| Phase | Content | Status |
| --- | --- | --- |
| 1 | Song, key and scale | Done |
| 2 | Live chords | Done |
| 3 | Theory, riffs, licks and progress | Pending |
| 4 | Raspberry Pi with HTTPS and login | Done, except sending the live chords from the PC |

In phase 4 the Raspberry Pi will not be able to hear the PC. Capture and detection will stay on the PC and send it the chords.
