#!/bin/sh
# Pulls main and (re)starts the stack. GitHub Actions runs this over SSH on every push (it is
# the only command the CI key may run), and it's safe to run by hand as deploy.
set -eu

# Wrapped in a function so the whole file is read before `git reset` rewrites it: sh reads a
# script as it goes, and would otherwise run a mix of the old and new versions.
main() {
  cd "$(dirname "$0")/../.."
  # One deploy at a time; a second push waits for the first instead of racing it.
  exec 9> /tmp/shohojatri-deploy.lock
  flock 9

  git fetch --quiet origin main
  # This checkout is the server's copy: it never has local edits worth keeping, and .env is
  # untracked, so a hard reset only ever moves it to what GitHub has.
  git reset --hard --quiet origin/main

  # --wait fails the deploy (and the GitHub Action) if the new API never turns healthy.
  # The API is down for the ~1 minute it takes to migrate, seed and start.
  docker compose -f deploy/droplet/compose.yml up -d --build --wait --remove-orphans
  docker image prune -f > /dev/null
  git log -1 --format='Deployed %h: %s'
}

main "$@"
exit
