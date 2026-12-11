# Deploying the pitch demo

Two hosts:

- **A DigitalOcean Droplet** (Singapore, `sgp1`) runs the API and Postgres in Docker, behind
  Caddy for HTTPS. Its files are in `deploy/droplet/`.
- **Vercel** (function region `sin1`) runs the web app from `apps/web`.

The browser only ever talks to the Vercel domain. Next.js rewrites `/api/v1/*` to the API, so the
auth cookies stay first-party.

```
browser ──https──▶ Vercel (Next.js, sin1) ──/api/v1/* rewrite──▶ Caddy :443 ──▶ API :8000 ──▶ Postgres
                                                                 └──────── one Droplet, sgp1 ────────┘
```

Only Caddy publishes ports (80, 443). The API and Postgres are reachable only from inside the
Droplet's Docker network. The Droplet's IPv4 never changes, which is the address Banglalink
AppLink allowlists.

Both deployments are public. The demo banner asks visitors not to enter real children's data. Pages
carry `noindex`. Login, sign-up and AI calls are rate-limited (see "Abuse protection" below).

## Before you start

You need:

- A DigitalOcean account with billing set up, and a GitHub account with admin rights on the
  repository the Droplet deploys from.
- A Vercel account.
- An OpenAI API key. Production refuses to start without one.
- A hostname for the API whose DNS you control, e.g. `api.example.org`. Caddy gets its
  Let's Encrypt certificate for this name. Without a domain, `<ip-with-dashes>.sslip.io`
  (e.g. `203-0-113-7.sslip.io`) resolves to the Droplet and works too.
- On your machine: `doctl` (`winget install DigitalOcean.Doctl`), and OpenSSH (built into
  Windows).

| Item | Size | Cost/month |
|---|---|---|
| Droplet | `s-1vcpu-1gb`, Ubuntu 24.04, `sgp1` | ~$6 |
| Droplet backups | weekly | +20% |
| Fixed outbound IP | the Droplet's own IPv4 | $0 |

The 1 GB size runs two uvicorn workers next to Postgres, with 1 GB of swap. If `dmesg` shows the
OOM killer, set `WEB_CONCURRENCY=1` or resize to 2 GB (`doctl compute droplet-action resize`).

## 1. Keys

Make two SSH keys on your machine. The private halves never leave it, except the CI key, which goes
into a GitHub secret.

```
ssh-keygen -t ed25519 -f ~/.ssh/shohojatri_admin -C shohojatri-admin
ssh-keygen -t ed25519 -f ~/.ssh/shohojatri_ci -N "" -C shohojatri-ci
```

- `shohojatri_admin` is yours: it logs in as `root` (setup only) and as `deploy`.
- `shohojatri_ci` is for GitHub Actions. On the Droplet it can only run `deploy.sh`: no shell, no
  port forwarding.

Then give `doctl` a token (DigitalOcean → **API** → **Generate New Token**). Choose **Custom
scopes** and tick only what this setup uses: Droplets, SSH keys, firewalls, domains, tags,
monitoring, plus read on regions, sizes and images. Give it an expiry, and leave out account and
billing. Paste it into this prompt, not into a chat:

```
doctl auth init --context shohojatri
doctl auth switch --context shohojatri
```

## 2. Create the Droplet

```
doctl compute ssh-key import shohojatri-admin --public-key-file ~/.ssh/shohojatri_admin.pub
doctl compute droplet create shohojatri-api --region sgp1 --size s-1vcpu-1gb \
  --image ubuntu-24-04-x64 --enable-backups --enable-monitoring --tag-name shohojatri \
  --ssh-keys "$(doctl compute ssh-key list --format ID,Name --no-header | awk '$2=="shohojatri-admin"{print $1}')" \
  --wait
doctl compute droplet get shohojatri-api --format PublicIPv4 --no-header
```

Add a cloud firewall too, in front of the one `setup.sh` turns on inside the Droplet:

```
doctl compute firewall create --name shohojatri-api --tag-names shohojatri \
  --inbound-rules "protocol:tcp,ports:22,address:0.0.0.0/0,address:::/0 protocol:tcp,ports:80,address:0.0.0.0/0,address:::/0 protocol:tcp,ports:443,address:0.0.0.0/0,address:::/0 protocol:udp,ports:443,address:0.0.0.0/0,address:::/0" \
  --outbound-rules "protocol:tcp,ports:all,address:0.0.0.0/0,address:::/0 protocol:udp,ports:all,address:0.0.0.0/0,address:::/0 protocol:icmp,address:0.0.0.0/0,address:::/0"
```

Point the API hostname's DNS **A record** at the Droplet's IPv4 now. Caddy can only get a
certificate once the name resolves.

## 3. Set up the server

From the repository root on your machine, with `<ip>` the Droplet's address and `<repo>` the SSH
clone URL (e.g. `git@github.com:owner/Shohojatri.git`):

```
ssh -i ~/.ssh/shohojatri_admin root@<ip> "sh -s -- <repo> '$(cat ~/.ssh/shohojatri_ci.pub)'" < deploy/droplet/setup.sh
```

`setup.sh` is safe to re-run. It:

- installs Docker, Compose, git, ufw and automatic security updates;
- adds 1 GB of swap;
- creates the `deploy` user, which your admin key and (restricted to `deploy.sh`) the CI key can
  log in as;
- turns off SSH password logins and opens only 22, 80 and 443;
- makes a read-only GitHub deploy key and clones the repository to `/home/deploy/shohojatri`;
- schedules the nightly database dump (see "Backups").

**The first run stops at the clone** for a private repository. It prints a public key: add it in
GitHub under **Settings → Deploy keys** (read-only, no write access), then run the same command
again.

## 4. Configure and start

```
ssh -i ~/.ssh/shohojatri_admin deploy@<ip>
cd shohojatri
sh deploy/droplet/init-env.sh api.example.org https://shohojatri.vercel.app
sh deploy/droplet/set-env.sh OPENAI_API_KEY        # asks for the key without showing it
sh deploy/droplet/deploy.sh
```

- `init-env.sh` writes `deploy/droplet/.env` from `.env.example`. It generates
  `POSTGRES_PASSWORD`, `JWT_SECRET` and `APPLINK_WEBHOOK_SECRET` once, and refuses to overwrite an
  existing `.env`.
- `set-env.sh` saves one value and restarts the API if it is running; before the first deploy it
  only saves it.
- `deploy.sh` builds the API image, then starts Postgres, the API and Caddy, and waits until all
  are healthy. On every start the API container (`apps/api/scripts/start.sh`):
  - runs `alembic upgrade head`;
  - seeds the demo data, because `SEED_DEMO=true` (see "Seeding" below);
  - starts uvicorn with 2 workers, trusting the `X-Forwarded-*` headers from Caddy.

Open `https://api.example.org/api/v1/health`. It should show `{"status":"ok","database":"ok"}`.

If the API never turns healthy, `docker compose -f deploy/droplet/compose.yml logs api` shows why. A
missing or invalid production variable stops the API at startup with a message such as:

```
ConfigurationError: ENV=production but: OPENAI_API_KEY is required; PUBLIC_WEB_URL must be …
```

If Caddy has no certificate, check `docker compose -f deploy/droplet/compose.yml logs caddy`.
Usually the DNS record doesn't point at the Droplet yet.

## 5. Deploy on every push (GitHub Actions)

`.github/workflows/deploy-api.yml` runs the API tests, then SSHes into the Droplet as `deploy`. The
CI key's forced command runs `deploy.sh`. Add three repository secrets (**Settings → Secrets and
variables → Actions**):

| Secret | Value |
|---|---|
| `DROPLET_HOST` | the Droplet's IPv4 |
| `DROPLET_SSH_KEY` | the contents of `~/.ssh/shohojatri_ci` (the private key) |
| `DROPLET_KNOWN_HOSTS` | the output of `ssh-keyscan -t ed25519 <ip>` |

With the GitHub CLI: `gh secret set DROPLET_SSH_KEY < ~/.ssh/shohojatri_ci`, and so on.

Then run the workflow once by hand (**Actions → Deploy API → Run workflow**) to check it.

## 6. Vercel: the web app

1. Sign in at <https://vercel.com>. Click **Add New…** → **Project**.
2. Import the same GitHub repository.
3. On the configure screen:
   - **Project Name**: e.g. `shohojatri`. It must match the `PUBLIC_WEB_URL` you gave `init-env.sh`.
     If it doesn't, run `set-env.sh PUBLIC_WEB_URL https://…` on the Droplet.
   - **Framework Preset**: Next.js (detected).
   - **Root Directory**: click **Edit**, choose `apps/web`, then **Continue**.
   - **Build and Output Settings**: leave the defaults, with no overrides. `apps/web/vercel.json` sets the install and build commands to pnpm 12.11.2 (the version in `package.json`'s `packageManager`; keep the two in sync). Vercel's own pnpm detection only reads the repository root, which has no `package.json`, and older pnpm versions can't read this lockfile. `pnpm build` downloads and checks the MediaPipe models and copies the WASM into `public/models`.
   - **Environment Variables**: add this for Production *and* Preview.

     | Name | Value |
     |---|---|
     | `API_ORIGIN` | `https://api.example.org` (the API hostname, no trailing slash) |
4. Click **Deploy** (about 2–4 min). `vercel.json` puts the functions in `sin1` (Singapore), next to the Droplet.
5. Open the deployment's address. It should redirect to `/bn` and show the demo banner.

`API_ORIGIN` is compiled into the rewrites at build time. After changing it, redeploy (see
"Redeploying").

## 7. Check it

From a checkout of this repository (Python 3.10+, no packages needed):

```
python scripts/smoke_test.py https://shohojatri.vercel.app
```

It runs the same flow through the web app, its rewrite and the API, against the real database:

1. `/health`;
2. logs in as `parent@demo.bd`;
3. runs a demo screening (questionnaire + replayed camera tasks) and finalizes it;
4. fetches the parent and doctor reports;
5. creates a share link and opens it without a login;
6. deletes the screening again (`--keep` leaves it).

To check the companion chat (it uses 8 of each demo user's daily LLM calls):

```
python scripts/try_chat.py https://shohojatri.vercel.app
```

It asks 8 sample questions as the parent, teacher and doctor, and prints each answer with its sources, the urgent flag, the time to the first text and the total time. **Streaming through the rewrite:** the chat answers with server-sent events, sent `Cache-Control: no-cache, no-transform` so that proxies don't buffer them, and Caddy flushes each chunk (`flush_interval -1`). If on Vercel the time to first text is close to the total time, the rewrite is buffering. The fix would be to call the API origin directly for `POST /children/{id}/chat` only, which needs CORS with credentials and cross-site cookies; it isn't built, because it hasn't been needed so far.

Then by hand, on a phone:

1. Open the site in Chrome on Android and log in as `parent@demo.bd` / `demo1234`.
2. Check that the home shows **Install app**, and that installing it puts the সহযাত্রী icon on the home screen.
3. Start a screening and answer a few questions; the models download in the background meanwhile.
4. Open the games: the camera must only start after you tap the button.
5. In the name game, "Call now" vibrates on Android and flashes the screen on iPhone.
6. On iPhone (Safari), the home shows the Share → Add to Home Screen steps instead of an install button.

## Redeploying

- **Code changes:** push to `main`.
  - The GitHub Action tests and redeploys the API only when something under `apps/api/`,
    `deploy/droplet/` or the workflow itself changed. A failing test stops the deploy.
  - The API is down for about a minute while the new container migrates, seeds and starts.
  - Vercel redeploys the web app on every push.
- **The API, by hand:** `ssh deploy@<ip> "sh shohojatri/deploy/droplet/deploy.sh"`, or
  **Actions → Deploy API → Run workflow**.
- **Vercel, by hand:** **Deployments** → the latest one → **⋯** → **Redeploy**. Do this after changing any environment variable, since `API_ORIGIN` is read at build time.
- **API environment variables:** `sh deploy/droplet/set-env.sh NAME value` on the Droplet. It saves
  the value and restarts the API. Leave out the value to be asked for it without echo
  (`ssh -t deploy@<ip> …`).
- **Rotating `JWT_SECRET`** logs everyone out: `set-env.sh JWT_SECRET "$(openssl rand -hex 32)"`.
- **Never change `POSTGRES_PASSWORD`** in `.env` alone: Postgres keeps the password it was first
  started with, and the API would be locked out.

## Seeding

- `SEED_DEMO=true` (the default in `.env.example`) runs `python -m app.seed` on every API start. It is idempotent: it only creates what is missing, so nothing is duplicated or reset.
- To stop seeding, `set-env.sh SEED_DEMO false`. Existing demo data stays.
- To re-seed, restart the API while `SEED_DEMO=true`:
  `docker compose -f deploy/droplet/compose.yml restart api`.
- The seeded accounts all use the password `demo1234`. That is fine for a pitch demo only.

## Backups

- **Nightly dump:** cron runs `deploy/droplet/backup.sh` at 03:30 Bangladesh time. It writes
  `~deploy/backups/shohojatri-<time>.dump` (`pg_dump -Fc`), keeps 14 days, and logs to
  `~deploy/backup.log`.
- **Weekly Droplet backups** (`--enable-backups`) copy the whole disk, dumps included, off the
  machine. The nightly dumps alone sit on the same disk as the database.
- **Restore** a dump (this replaces what is in the database):

  ```
  cd ~/shohojatri
  docker compose -f deploy/droplet/compose.yml stop api
  docker compose -f deploy/droplet/compose.yml exec -T db \
    pg_restore -U shohojatri -d shohojatri --clean --if-exists < ~/backups/shohojatri-<time>.dump
  docker compose -f deploy/droplet/compose.yml start api
  ```

- **Copy a dump to your machine:** `scp deploy@<ip>:backups/shohojatri-<time>.dump .`

## Server upkeep

- Security updates install themselves. Some need a reboot: `ssh root@<ip> reboot`. Every container
  restarts on its own (`restart: unless-stopped`).
- Disk: `df -h /` and `docker system df`. Container logs are capped at 50 MB each. `deploy.sh`
  prunes old images.
- Logs: `docker compose -f deploy/droplet/compose.yml logs -f api` (or `caddy`, `db`).
- The DigitalOcean dashboard graphs CPU, memory and disk (`--enable-monitoring`) and can email
  alerts (**Monitoring → Create alert policy**).

## Abuse protection

The deployment is public, so these are on by default. Each is a variable in
`deploy/droplet/.env`; `0` turns a limit off.

| Variable | Default | Effect |
|---|---|---|
| `LOGIN_ATTEMPTS_PER_IP` | 30 / 15 min | All logins from one address. |
| `LOGIN_FAILURES_PER_ACCOUNT` | 10 / 15 min | Wrong passwords for one account. Successful logins don't count, so a room full of people can share `parent@demo.bd`. |
| `SIGNUPS_PER_IP` | 10 / hour | New accounts from one address. |
| `LLM_DAILY_CAP` | 50 / user / day | OpenAI calls (Bangladesh day). Past it, AI features fall back as if unconfigured. |
| `OTP_REQUESTS_PER_IP` | 10 / hour | Password-reset codes requested from one address. |
| `OTP_DAILY_CAP_PER_PHONE` | 3 / number / day | Codes per number (Bangladesh day). Counts numbers with no account too, or the cap itself would reveal who is registered. |
| `OTP_VERIFY_ATTEMPTS` | 5 / code | Guesses per code, after which even the right one fails. |
| `SMS_DAILY_CAP` | 500 / day | Campaign messages we will send in a day, hit before AppLink's own E1319. |

- Counts live in Postgres, so they hold across both workers.
- Addresses and identifiers are stored only as SHA-256 hashes.
- The client address comes from `X-Forwarded-For`, set by Vercel's rewrite and passed on by Caddy
  (`trusted_proxies` in `deploy/droplet/Caddyfile`). Anyone calling the API hostname directly can
  forge that header. That was also true on the previous host.
- Screening task uploads are capped at 5 MB.
- **Shared-IP caveat:** a whole room on one Wi-Fi shares one public address. If an audience of more than ~30 people logs in within 15 minutes, raise `LOGIN_ATTEMPTS_PER_IP` for the event.
- A repeat reset request within 60 seconds returns the same code and sends nothing, so a double-tapped button cannot charge anyone twice.

## The review panel

A submitted screening waits for a human, so **a deploy with nobody on the panel leaves parents
waiting indefinitely.** After the first deploy:

1. Log in as the admin, open **Specialists**, and put at least one specialist on the review
   panel. They need a registration number first — it is printed on every report they sign.
2. `GET /admin/panel` (the admin's "Review panel" page) shows what is queued, the longest wait
   and who is on the panel. It warns when screenings are waiting and the panel is empty.

`python -m app.seed` already puts `doctor@demo.bd` on the panel, so a demo deploy works out of
the box.

## Videos (Cloudflare R2)

**Optional.** Without it the app runs exactly as before: no parent is asked about video, and the
doctor reviews the measurements (SCREENING_SPEC §4.10). With it, a parent may tick "send short
videos of the games", and the doctor holding the review can watch them.

Why R2: it speaks the S3 API, the first 10 GB a month are free (about 650 screenings at ~15 MB),
and it never charges for downloads, which is what a doctor watching videos is. Cloudflare asks for
a card to turn R2 on even on the free tier. DigitalOcean Spaces (from $5/month for 250 GB) or AWS
S3 work with the same variables if you'd rather not.

1. **Bucket.** Cloudflare dashboard → R2 → Create bucket: `shohojatri-clips`, location
   Asia-Pacific. Leave **public access off**: every read and write is a presigned URL.
2. **CORS** (bucket → Settings → CORS policy). The browser PUTs the video straight to the bucket,
   so the web app's origin must be allowed:

   ```json
   [
     {
       "AllowedOrigins": ["https://shohojatri.vercel.app", "http://localhost:3000"],
       "AllowedMethods": ["PUT", "GET", "HEAD"],
       "AllowedHeaders": ["content-type"],
       "MaxAgeSeconds": 3600
     }
   ]
   ```

   `http://localhost:3000` is there so uploads also work from `pnpm dev`; it grants nothing on
   its own, since every request still needs a presigned URL from the API. Origins match exactly:
   `http://127.0.0.1:3000` is a different one.
3. **Lifecycle** (bucket → Settings → Object lifecycle rules): add "Delete objects 90 days after
   upload". The app deletes every clip well before that; this rule is the backstop for anything
   it misses, and is what the spec's 90-day ceiling rests on.
4. **Token.** R2 → Manage API tokens → Create API token: permission **Object Read & Write**,
   applied to **this bucket only**. Copy the Access Key ID, the Secret Access Key and the S3
   endpoint (`https://<account-id>.r2.cloudflarestorage.com`). The secret is shown once.
5. **Configure the Droplet**:

   ```
   sh deploy/droplet/set-env.sh S3_ENDPOINT_URL https://<account-id>.r2.cloudflarestorage.com
   sh deploy/droplet/set-env.sh S3_BUCKET shohojatri-clips
   sh deploy/droplet/set-env.sh S3_ACCESS_KEY_ID
   sh deploy/droplet/set-env.sh S3_SECRET_ACCESS_KEY     # asks without showing it
   ```

   All four or none: set only some and the API refuses to start.
6. **Nightly purge.** `setup.sh` installs it. On a Droplet set up before videos existed, add it
   once as root:

   ```
   echo '0 22 * * * deploy docker compose -f /home/deploy/shohojatri/deploy/droplet/compose.yml exec -T api python -m app.jobs.purge_clips >> /home/deploy/purge-clips.log 2>&1' > /etc/cron.d/shohojatri-purge-clips
   ```

7. **Check the bucket** from the API, which also checks the signing and CORS:

   ```
   cd apps/api && uv run python -m scripts.check_bucket http://localhost:3000 https://shohojatri.vercel.app
   # on the Droplet:
   docker compose -f deploy/droplet/compose.yml exec -T api python -m scripts.check_bucket https://shohojatri.vercel.app
   ```

   It writes, reads and deletes one tiny object under `healthcheck/`, then asks the bucket
   whether each origin may upload. Every line should say `ok`.
8. **Check it** on a real phone (a laptop camera works too): as the parent, start a screening,
   tick the video question on the activities page, play the name game, and send. As
   `doctor@demo.bd`, claim it: "Videos of the games" should play, and "Call 1" should jump to the
   first call. In R2 the object sits under `screenings/<id>/`. If the upload fails, the browser
   console shows the bucket's answer: a CORS error means step 2, a 403 means the token or the
   clock.

## Counselling calls (LiveKit)

**Optional.** Without it the whole counselling feature is hidden — no "Talk to a doctor" card, no
booking, every `/counselling` route 404s (COUNSELLING_SPEC §7.1). With it, parents book a short
call with a doctor on the counselling panel and talk in the browser.

The pilot uses **LiveKit Cloud** (its free tier covers a pilot's minutes). Moving to a server on
our own Droplet later (PROMPTS.md C6) changes only these variables.

1. **Project.** cloud.livekit.io → New project. The only region choices are the United States
   and the European Union: that is the project's *data* region (logs, room records), fixed once
   chosen. It does not decide where calls go — LiveKit routes each call through its servers
   nearest the people on it, and keeping calls in one region ("region pinning") needs the Scale
   plan. We picked the EU for its stricter data-protection law. Settings → Keys → create a key:
   note the **URL** (`wss://<project>.livekit.cloud`), the **API key** and the **API secret**
   (shown once).
2. **Webhook.** Settings → Webhooks → add `https://<API origin>/api/v1/calls/webhook`, signed with
   the same key. This is how the app learns who joined and when; without it every session is
   decided as "doctor didn't join" and every ৳10 goes back as a credit.
3. **Configure the Droplet**:

   ```
   sh deploy/droplet/set-env.sh LIVEKIT_URL wss://<project>.livekit.cloud
   sh deploy/droplet/set-env.sh LIVEKIT_API_KEY
   sh deploy/droplet/set-env.sh LIVEKIT_API_SECRET     # asks without showing it
   ```

   All three of URL, key and secret, or none: set only some and the API refuses to start.
   Leave `LIVEKIT_REGION` unset on LiveKit Cloud: it is the place the consent screen names for
   where the call goes, and without region pinning we can't promise one. Unset, the screen says
   the call goes through LiveKit's servers without naming a place. Set it only once calls are
   pinned (Scale plan) or self-hosted (C6).
4. **Every-5-minutes job.** `setup.sh` installs it. On a Droplet set up before counselling
   existed, add it once as root:

   ```
   echo '*/5 * * * * deploy docker compose -f /home/deploy/shohojatri/deploy/droplet/compose.yml exec -T api python -m app.jobs.settle_sessions >> /home/deploy/settle-sessions.log 2>&1' > /etc/cron.d/shohojatri-settle-sessions
   ```

   It releases payment holds that lapsed, sends the 1-hour and 15-minute reminders, and decides
   each finished call's outcome. Opening the bookings list also does this, so nothing is stuck if
   cron misses a run — but reminders only go out from the job.
5. **Put a doctor on the panel**: as admin, **Counselling** → switch them on with a fee. They set
   their own hours under **Sessions → Hours and fee**.
6. **Check it**, phone to laptop: as the parent book a session at least 2 hours ahead (with CaaS
   off it is free, or paid by a seeded credit), come back 10 minutes before, **Join the call**;
   as the doctor, join from **Sessions**. Then check the LiveKit dashboard's webhook log shows
   `participant_joined` delivered with 200, and after the window closes (end + 15 minutes) the
   session reads **Done**.

**Phones:** Facebook and Messenger's in-app browsers often block the microphone; the pre-join
screen detects them and offers Chrome. Test on a cheap Android and an iPhone on Banglalink 4G
before the pilot (PROMPTS.md C0 step 4 and C5's device matrix) — that has not been done yet.

## SMS and OTP (Banglalink AppLink)

**Nothing here is needed for the demo.** Leave `APPLINK_APPLICATION_ID` and `APPLINK_PASSWORD`
unset and the app runs exactly as before: the login screen keeps its "contact the team" help
text instead of offering a reset by SMS, and campaign messages are delivered in-app only. Set
only one of the two and the service refuses to start, because half-configured fails silently on
the first send.

### What is still blocked

| | |
|---|---|
| **App approval** | The AppLink app is registered for Banglalink (SMS + Subscription) but not yet approved. `APPLICATION_ID` (format `APP_000375`) appears in the dashboard on approval; the API key is emailed. |
| **The IP allowlist** | AppLink only accepts calls from provisioned addresses and answers `E1303` otherwise. Ask them to allowlist the Droplet's IPv4. |
| **Who pays** | The subscriber is charged per message on this registration. `docs/OPEN_QUESTIONS.md` #22–#24 must be settled before a single message goes to a real parent. |

### The static IP

The Droplet calls AppLink from its own public IPv4, which stays the same for the Droplet's
lifetime, so `APPLINK_PROXY_URL` stays empty. **Destroying and re-creating the Droplet changes
the address.** To keep one address across re-creations, assign a DigitalOcean Reserved IP. Note
that outbound traffic still leaves from the Droplet's own IPv4 unless you route it through the
Reserved IP's anchor gateway, so allowlist whichever address `curl -4 ifconfig.me` prints on the
Droplet.

Start the allowlist request **the day the app is approved**, not the day of a demo: it goes
through their support.

### The three webhooks

AppLink signs nothing, so each registered URL carries a secret and anything else gets a 404:

```
https://api.example.org/api/v1/sms/inbound?k=<APPLINK_WEBHOOK_SECRET>
https://api.example.org/api/v1/sms/subscription-notifications?k=<APPLINK_WEBHOOK_SECRET>
https://api.example.org/api/v1/sms/delivery-reports?k=<APPLINK_WEBHOOK_SECRET>
```

`init-env.sh` generates `APPLINK_WEBHOOK_SECRET`; read it with
`grep APPLINK_WEBHOOK_SECRET deploy/droplet/.env` on the Droplet and paste the full URLs into
AppLink's app registration. Two of the three were registered without the secret and need
updating; **`/sms/delivery-reports` is new and needs adding**. With the variable unset all three
answer 404 on purpose.

A webhook payload can only record an event, move a delivery state or switch someone's messages
off. It can never change a password, grant access or create a session.

### Mobile-balance payments (CaaS)

When registering the app, enable CaaS on the **CHARGING** tab and give it this charging
notification URL (same secret as the SMS webhooks):

```
https://api.example.org/api/v1/caas/charging-notification?k=<APPLINK_WEBHOOK_SECRET>
```

Once AppLink approves CaaS for the app, `sh deploy/droplet/set-env.sh APPLINK_CAAS_ENABLED true`.
`GET /api/v1/client-config` then reports `"caas_available": true`. Nothing can be bought until a
product is added to `app/core/caas_products.py` (COMPANION_SPEC §18, OPEN_QUESTIONS #30). While
the app is in Limited Production only whitelisted numbers can be charged (`E1343`); test with a
team SIM, and expect a real charge on it.

### The first live test

1. Set both credentials with `set-env.sh`; confirm `GET /api/v1/client-config` reports
   `"otp_available": true`.
2. Reset the password of a **team** account on a Banglalink SIM — not a parent's.
3. Read the `applink_events` row from `/sms/subscription-notifications` to see what the
   verification did to the subscription, and check the bill on that SIM (#22).
4. Send one campaign to that same SIM only (audience `district`, a district only it is in).

`scripts/smoke_test.py` deliberately never sends a real code or message: it would charge a real
person on every deploy check.

## Moving off Render

The API and database ran on Render until this setup replaced it. To finish the move:

1. **Data.** The demo needs none: an empty database migrates and re-seeds on the first start. To
   keep what's on Render, allow your IP on the Render database (**shohojatri-db → Access
   Control**), then:

   ```
   pg_dump -Fc "<Render external connection string>" > render.dump
   scp render.dump deploy@<ip>:
   ```

   and restore it on the Droplet as in "Backups", before the first `deploy.sh` or with the API
   stopped.
2. Point Vercel's `API_ORIGIN` at the new hostname and redeploy. Run `scripts/smoke_test.py`.
3. Re-register the AppLink webhooks on the new hostname (if they were registered).
4. In Render, delete the `shohojatri-api` service and the `shohojatri-db` database, then the
   Blueprint. Delete `render.yaml` from the repository in the same change that updates this
   section.

## Where things are

| What | Where |
|---|---|
| Stack (Caddy, API, Postgres) | `deploy/droplet/compose.yml`, `deploy/droplet/Caddyfile` |
| Server setup, env, deploy, backups | `deploy/droplet/setup.sh`, `init-env.sh`, `set-env.sh`, `deploy.sh`, `backup.sh` |
| Production variables | `deploy/droplet/.env.example` (on the Droplet: `deploy/droplet/.env`) |
| CI deploy | `.github/workflows/deploy-api.yml` |
| API image and start | `apps/api/Dockerfile`, `apps/api/scripts/start.sh` |
| API settings and production checks | `apps/api/app/core/config.py`, `apps/api/.env.example` |
| Web rewrites, cache headers | `apps/web/next.config.ts` |
| Vercel region | `apps/web/vercel.json` |
| Service worker | `apps/web/src/sw/sw.ts` (built by `src/app/serwist/[path]/route.ts`) |
| MediaPipe files | `apps/web/scripts/mediapipe-assets.mjs`, `scripts/prepare-models.mjs` → `public/models/<version>/` |
| Smoke test | `scripts/smoke_test.py` |
| Claude Code guard rails (no `doctl … delete`, no volume removal over SSH) | `.claude/settings.json` |
