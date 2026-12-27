"""The updater of the Raspberry Pi, with real git and stand-ins for systemd, pip and the app."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="runs on the Raspberry Pi")
SCRIPT = Path(__file__).parent.parent / "deploy" / "update.sh"


class Pi:
    def __init__(self, tmp):
        self.origin, self.home, self.log = tmp / "origin", tmp / "guitar", tmp / "log"
        fakes = tmp / "bin"
        fakes.mkdir()
        self.log.touch()
        self.offline = tmp / "offline"
        self._write(fakes / "systemctl", f'echo "$*" >> {self.log}')
        self._write(fakes / "curl", "[ ! -e broken ]")
        self.env = {**os.environ, "PATH": f"{fakes}:{os.environ['PATH']}", "GUITAR_TRIES": "1",
                    **{f"GIT_{who}_{what}": "test" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")}}
        self.origin.mkdir()
        self.git(self.origin, "init", "-q", "-b", "production")
        (self.origin / "deploy").mkdir()
        self._write(self.origin / "deploy" / "update.sh", SCRIPT.read_text())
        (self.origin / ".gitignore").write_text(".venv/\n.env\n")
        self.first = self.publish("one")
        self.git(tmp, "clone", "-q", str(self.origin), str(self.home))
        (self.home / ".env").write_text("secret")
        (self.home / ".venv" / "bin").mkdir(parents=True)
        self._write(self.home / ".venv" / "bin" / "pip", f"[ ! -e {self.offline} ]")

    def _write(self, path, body):
        path.write_text(body if body.startswith("#!") else f"#!/bin/sh\n{body}\n")
        path.chmod(0o755)

    def git(self, where, *args):
        return subprocess.run(["git", *args], cwd=where, env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def publish(self, name):
        (self.origin / name).touch()
        self.git(self.origin, "add", "-A")
        self.git(self.origin, "commit", "-q", "-m", name)
        return self.git(self.origin, "rev-parse", "HEAD")

    def update(self):
        return subprocess.run([str(self.home / "deploy" / "update.sh")], env=self.env, capture_output=True, text=True)

    @property
    def version(self):
        return self.git(self.home, "rev-parse", "HEAD")

    @property
    def restarts(self):
        return self.log.read_text().count("restart guitar.service")


@pytest.fixture
def pi(tmp_path):
    return Pi(tmp_path)


def test_nothing_new_leaves_the_app_alone(pi):
    assert pi.update().returncode == 0
    assert pi.restarts == 0


def test_moves_to_the_new_version_and_keeps_the_settings(pi):
    new = pi.publish("two")
    assert pi.update().returncode == 0
    assert pi.version == new
    assert pi.restarts == 1
    assert (pi.home / ".env").read_text() == "secret"


def test_goes_back_when_the_new_version_does_not_answer_and_does_not_insist(pi):
    pi.publish("broken")
    assert pi.update().returncode == 1
    assert pi.version == pi.first
    assert pi.restarts == 2
    assert pi.update().returncode == 0
    assert pi.restarts == 2


def test_a_failed_download_is_tried_again(pi):
    new = pi.publish("two")
    pi.offline.touch()
    assert pi.update().returncode == 1
    assert (pi.version, pi.restarts) == (pi.first, 0)
    pi.offline.unlink()
    assert pi.update().returncode == 0
    assert pi.version == new
