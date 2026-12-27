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

## Opening it to the internet

The app listens on `127.0.0.1:8000` only. A web server with HTTPS goes in front of it, for example [Caddy](https://caddyserver.com):

```
guitar.example.org {
	encode gzip
	reverse_proxy 127.0.0.1:8000
}
```

1. In the router, forward ports 80 and 443 to the Pi, and nothing else.
2. In the Spotify dashboard, add the redirect URI `https://guitar.example.org/callback`.
3. In `~/guitar/.env`, set `SPOTIFY_REDIRECT_URI` to that same address. The app then answers to that name and sends its cookies only over HTTPS.
4. Restart it: `systemctl --user restart guitar`.

To let someone in, add their Spotify account under User Management in the dashboard. Everyone else is turned away after signing in.

**Listen** does not appear there: chords are detected from the sound of a PC. Songs heard before show their saved chords.

## Looking at it

```
systemctl --user status guitar
journalctl --user -u guitar -u guitar-update -n 50
```
