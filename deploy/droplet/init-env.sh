#!/bin/sh
# Writes deploy/droplet/.env from .env.example with the secrets generated, once:
#   sh deploy/droplet/init-env.sh <api-domain> <public-web-url>
# It refuses to overwrite an existing .env: a new POSTGRES_PASSWORD would lock the API out of
# the database, and a new JWT_SECRET would log everyone out. Change values with set-env.sh.
set -eu
cd "$(dirname "$0")"

API_DOMAIN=${1:?usage: init-env.sh <api-domain> <public-web-url>}
PUBLIC_WEB_URL=${2:?usage: init-env.sh <api-domain> <public-web-url>}

if [ -e .env ]; then
  echo ".env already exists; use set-env.sh to change a value." >&2
  exit 1
fi

umask 077
# Hex, so the values are safe inside DATABASE_URL and the webhook URLs without escaping.
sed \
  -e "s|^API_DOMAIN=$|API_DOMAIN=$API_DOMAIN|" \
  -e "s|^PUBLIC_WEB_URL=$|PUBLIC_WEB_URL=$PUBLIC_WEB_URL|" \
  -e "s|^POSTGRES_PASSWORD=$|POSTGRES_PASSWORD=$(openssl rand -hex 24)|" \
  -e "s|^JWT_SECRET=$|JWT_SECRET=$(openssl rand -hex 32)|" \
  -e "s|^APPLINK_WEBHOOK_SECRET=$|APPLINK_WEBHOOK_SECRET=$(openssl rand -hex 24)|" \
  .env.example > .env

echo "Wrote deploy/droplet/.env. Still to set: OPENAI_API_KEY (sh deploy/droplet/set-env.sh OPENAI_API_KEY)."
