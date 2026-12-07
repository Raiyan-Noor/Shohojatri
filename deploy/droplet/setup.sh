#!/bin/sh
# One-time setup of a fresh Ubuntu 24.04 Droplet, run as root from your machine:
#   ssh root@<ip> "sh -s -- <repo-ssh-url> '<ci-public-key>'" < deploy/droplet/setup.sh
# Safe to re-run: every step checks whether it's already done. Steps: docs/DEPLOY.md.
set -eu

REPO_URL=${1:?usage: setup.sh <repo-ssh-url> [ci-public-key]}
CI_PUBKEY=${2:-}
APP_DIR=/home/deploy/shohojatri

export DEBIAN_FRONTEND=noninteractive
# A new Droplet runs its own first-boot package update; apt is locked until it finishes.
cloud-init status --wait > /dev/null 2>&1 || true
apt-get -o DPkg::Lock::Timeout=300 update -q
apt-get -o DPkg::Lock::Timeout=300 upgrade -yq
apt-get -o DPkg::Lock::Timeout=300 install -yq docker.io docker-compose-v2 git ufw unattended-upgrades
systemctl enable --now docker

# Security updates install themselves; a reboot is still yours to schedule.
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF

# 1 GB of swap: an image build or a burst of requests should slow down, not hit the OOM killer.
if [ -z "$(swapon --show)" ]; then
  fallocate -l 1G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

# Everything runs as `deploy`, not root. Membership of `docker` is root-equivalent on this
# host, which is why the CI key below is pinned to one command.
if ! id deploy >/dev/null 2>&1; then
  adduser --disabled-password --gecos "" deploy
fi
usermod -aG docker deploy
install -d -m 700 -o deploy -g deploy /home/deploy/.ssh
touch /home/deploy/.ssh/authorized_keys
# Your own key (the one root was created with) also logs in as deploy.
while IFS= read -r key; do
  [ -n "$key" ] && ! grep -qxF "$key" /home/deploy/.ssh/authorized_keys \
    && echo "$key" >> /home/deploy/.ssh/authorized_keys
done < /root/.ssh/authorized_keys
# The GitHub Actions key may only run deploy.sh: no shell, no forwarding.
if [ -n "$CI_PUBKEY" ] && ! grep -qF "$CI_PUBKEY" /home/deploy/.ssh/authorized_keys; then
  echo "command=\"sh $APP_DIR/deploy/droplet/deploy.sh\",restrict $CI_PUBKEY" \
    >> /home/deploy/.ssh/authorized_keys
fi
chown deploy:deploy /home/deploy/.ssh/authorized_keys
chmod 600 /home/deploy/.ssh/authorized_keys

# Keys only.
echo 'PasswordAuthentication no' > /etc/ssh/sshd_config.d/10-shohojatri.conf
systemctl reload ssh

# Only SSH and HTTPS (80 is for Let's Encrypt and the redirect). Postgres and the API publish
# no ports, so Docker's habit of bypassing ufw for published ports doesn't expose them.
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443
ufw --force enable

# A read-only deploy key, so the Droplet can pull the repository.
if [ ! -f /home/deploy/.ssh/github ]; then
  sudo -u deploy ssh-keygen -q -t ed25519 -N "" -C "shohojatri-droplet" -f /home/deploy/.ssh/github
  sudo -u deploy sh -c 'printf "Host github.com\n  IdentityFile ~/.ssh/github\n  IdentitiesOnly yes\n" >> ~/.ssh/config'
  sudo -u deploy sh -c 'ssh-keyscan -t ed25519 github.com >> ~/.ssh/known_hosts 2>/dev/null'
fi

if [ ! -d "$APP_DIR/.git" ]; then
  if ! sudo -u deploy git clone --quiet "$REPO_URL" "$APP_DIR"; then
    echo
    echo "Could not clone $REPO_URL. Add this as a read-only deploy key on GitHub"
    echo "(repository Settings -> Deploy keys), then run setup.sh again:"
    echo
    cat /home/deploy/.ssh/github.pub
    exit 1
  fi
fi

# Nightly database dump at 03:30 Bangladesh time (the Droplet's clock is UTC).
cat > /etc/cron.d/shohojatri-backup <<EOF
30 21 * * * deploy sh $APP_DIR/deploy/droplet/backup.sh >> /home/deploy/backup.log 2>&1
EOF

# Nightly at 04:00 Bangladesh time: delete game videos past their retention (SCREENING_SPEC
# §4.10). Harmless when no bucket is configured.
cat > /etc/cron.d/shohojatri-purge-clips <<EOF
0 22 * * * deploy docker compose -f $APP_DIR/deploy/droplet/compose.yml exec -T api python -m app.jobs.purge_clips >> /home/deploy/purge-clips.log 2>&1
EOF

# Every 5 minutes: counselling housekeeping (COUNSELLING_SPEC §4.4, §7.4) — release lapsed
# payment holds, send the 1-hour and 15-minute reminders, decide finished calls' outcomes.
# Harmless when LiveKit is not configured: there are no bookings.
cat > /etc/cron.d/shohojatri-settle-sessions <<EOF
*/5 * * * * deploy docker compose -f $APP_DIR/deploy/droplet/compose.yml exec -T api python -m app.jobs.settle_sessions >> /home/deploy/settle-sessions.log 2>&1
EOF

echo
echo "Done. Next, as deploy: sh deploy/droplet/init-env.sh (docs/DEPLOY.md)."
