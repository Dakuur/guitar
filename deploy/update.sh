#!/usr/bin/env bash
# Moves this copy to the last version that passed the tests on GitHub.
# guitar-update.timer runs it every minute on the Raspberry Pi.
set -euo pipefail

fetch_dependencies() { git checkout -q --detach "$1" && .venv/bin/pip install -q --require-hashes -r deploy/requirements.txt; }

start() {
  systemctl --user restart guitar.service || return 1
  for ((i = 0; i < ${GUITAR_TRIES:-20}; i++)); do
    sleep 1
    curl -fsS -m 3 -o /dev/null http://127.0.0.1:8000/ && return 0
  done
  return 1
}

# In a function, so that bash has read it all before the file is replaced.
main() {
  cd "$(dirname "$(readlink -f "$0")")/.."
  exec 9> .git/guitar-update.lock
  flock -n 9 || exit 0

  git fetch -q origin +production:refs/remotes/origin/production
  local old new failed=.git/guitar-failed
  old=$(git rev-parse HEAD)
  new=$(git rev-parse refs/remotes/origin/production)
  if [[ $new == "$old" || $new == "$(cat "$failed" 2> /dev/null)" ]]; then exit 0; fi

  if ! fetch_dependencies "$new"; then
    echo "Could not prepare ${new:0:7}, trying again in a minute"
    git checkout -q --detach "$old"
    exit 1
  fi
  if ! start; then
    echo "${new:0:7} does not answer, going back to ${old:0:7}"
    echo "$new" > "$failed"
    fetch_dependencies "$old" && start
    exit 1
  fi
  echo "Updated from ${old:0:7} to ${new:0:7}"
  exit 0
}

main
