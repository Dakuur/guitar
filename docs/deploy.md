# Deployment

A push to `main` reaches the Raspberry Pi on its own in a few minutes.

1. GitHub Actions runs every test on the same kind of processor and Python as the Pi, and starts the app.
2. If all of it passes, it moves the `production` branch to that commit.
3. The Pi looks at `production` every minute. When it changes, it installs that version and restarts the app.
4. If the new version does not answer, the Pi goes back to the previous one and waits for the next.

The Pi asks GitHub, and nothing connects to the Pi. That way there are no open ports or stored passwords, and nobody can run code on it from a pull request, which a self-hosted runner in a public repository would allow.

## First installation

The Pi needs git, curl and Python 3.11 with `python3-venv`. Checked on a Raspberry Pi 5 with Raspberry Pi OS 12. From the project folder on the PC, in Git Bash:

```
ssh rpi5.local 'bash -s' < deploy/install.sh
scp .env rpi5.local:guitar/.env
ssh rpi5.local 'bash -s' < deploy/install.sh
```

The first run downloads the project and stops to ask for the settings. The second one starts it. It runs as a normal user, without root. After a change in the `.service` or `.timer` files, run it again.

## Opening it

The app has no login yet, so on the Pi it only answers to the Pi itself. Open it from the PC through SSH:

```
ssh -N -L 8000:127.0.0.1:8000 rpi5.local
```

Then go to http://127.0.0.1:8000. Close the copy on the PC first, as both use port 8000. The Pi keeps its own Spotify connection, keys and chords.

**Listen** does not work there: chords are detected from the sound of the PC.

## Looking at it

```
systemctl --user status guitar
journalctl --user -u guitar -u guitar-update -n 50
```
