# guitar

A personal electric guitar assistant. It listens to what Spotify is playing and shows the key, the scale and the chords on the fretboard, live.

![The page following a test song](docs/img/app.png)

## What it does

- **Current song**, second by second.
- **Automatic key and BPM**. If the key is wrong, you can fix it by hand and it is remembered.
- **22-fret neck** with root, 3, 5 and 7 in colour, 11 scales and 3 tunings.
- **Live chords** detected from the audio. The second time a song plays, you also see the chords ahead.
- **Likely chords ahead** the first time too, by learning the progression as it repeats.
- **Chord shapes**: select any chord to see how to play it in the current tuning.
- **Full screen** with everything in view, over the blurred album cover.
- **Key suggestion** when the chords being played fit another key better.

## How it works

![Connection diagram](docs/img/architecture.png)

The Spotify API says what is playing and at which position, but gives no audio or chords. The chords come from the sound the Spotify app plays on the PC. See [docs/how-it-works.md](docs/how-it-works.md) for the details.

## Limits

- Audio capture needs Windows and the Spotify desktop app.
- It tells major and minor chords apart, but not sevenths, tabs or solos.
- Accuracy has only been measured with synthetic chords. With real music it varies a lot: it follows some songs well and jumps between wrong chords in others.
- Only Spotify accounts added to the app in the Spotify dashboard can sign in.
- A corrected key is shared by everyone who uses the same server.

## Setup

You need Python 3.11 or later, Spotify Premium and an app in the [Spotify dashboard](https://developer.spotify.com/dashboard) with the redirect URI `http://127.0.0.1:8000/callback`.

1. Create the environment: `uv venv`
2. Install: `uv pip install fastapi uvicorn httpx python-dotenv numpy pytest`
3. Copy `.env.example` to `.env` and add your Client ID. The Client Secret is not needed.

## Run

```
.venv\Scripts\python -m uvicorn app.main:build --factory --host 127.0.0.1 --port 8000 --timeout-graceful-shutdown 2
```

Open http://127.0.0.1:8000, sign in with Spotify and select **Listen**.

## Deploy

Every push to `main` that passes the tests is installed on a Raspberry Pi. See [docs/deploy.md](docs/deploy.md).

## Tests

The JavaScript tests need Node.js.

```
npm test
.venv\Scripts\python -m pytest
```

## Credits

Key and BPM: [ReccoBeats](https://reccobeats.com). Interface designed with [unslop](https://github.com/heydamir/unslop) by Damir Sokolovsky (CC BY 4.0). Font: Instrument Sans (OFL). Personal project, not affiliated with Spotify.
