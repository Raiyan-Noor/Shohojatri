#!/bin/sh
# Sets one variable in deploy/droplet/.env, then restarts the API so it takes effect.
#   sh deploy/droplet/set-env.sh NAME value
#   sh deploy/droplet/set-env.sh NAME        # asks for the value without echoing it (ssh -t)
# The prompt form keeps secrets such as OPENAI_API_KEY out of shell history and chat logs.
set -eu
cd "$(dirname "$0")"

NAME=${1:?usage: set-env.sh NAME [value]}
case "$NAME" in
  *[!A-Z0-9_]* | "") echo "Not a variable name: $NAME" >&2; exit 1 ;;
esac
[ -f .env ] || { echo "No .env yet; run init-env.sh first." >&2; exit 1; }

if [ $# -ge 2 ]; then
  VALUE=$2
else
  printf '%s: ' "$NAME"
  stty -echo
  read -r VALUE
  stty echo
  echo
fi

# Rewritten rather than edited with sed, which would mangle a value containing & or \.
umask 077
grep -v "^$NAME=" .env > .env.tmp || true
printf '%s=%s\n' "$NAME" "$VALUE" >> .env.tmp
mv .env.tmp .env
echo "Set $NAME."

# Only the API reads .env at runtime; up -d recreates it when its environment changed. Before
# the first deploy there is nothing to restart: deploy.sh starts the stack with the new value.
if [ -n "$(docker compose -f compose.yml ps --status running -q api)" ]; then
  docker compose -f compose.yml up -d --wait api
else
  echo "The API isn't running; deploy.sh will start it with this value."
fi
