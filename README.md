<p align="center">
  <img src="apps/web/public/brand/logo_shoho_en.png" alt="Shohojatri (সহযাত্রী)" width="340">
</p>

# Shohojatri · সহযাত্রী

**From first worry to long-term support.** Shohojatri ("companion" in Bangla) is a Bangla-first,
bilingual web app that follows a child from a parent's first developmental concern to long-term
autism support. One child, one continuous record.

- **Screening:** a parent answers 20 questions and plays a few short camera games with their
  child. The app turns what the camera sees into measurements and drafts an assessment. **A doctor
  on the Shohojatri panel reviews it and signs the result.** The app itself never diagnoses.
- **Companion:** after a diagnosis, parents, teachers and specialists keep one shared record of the
  child. An AI assistant answers questions from that record and writes a status report on demand.
- **Talk to a doctor:** a parent books a short call with a registered doctor and pays the ৳10
  booking charge from their Banglalink mobile balance, through **Banglalink AppLink**.

It is a working proof of concept, built for a pitch and early pilot conversations in Bangladesh.

---

## Try it live

### **https://shohojatri.vercel.app**

No sign-up is needed. The app opens in Bangla. Switch to English with the language toggle in the
header, or start at <https://shohojatri.vercel.app/en/login>.

> **This is a public demo with fictional data.** The accounts are shared, so other people may be
> using them at the same time. Please don't enter a real child's details.

Every demo account uses the password **`demo1234`**:

| Sign in as | Email | What you'll find |
|---|---|---|
| **Parent** | `parent@demo.bd` | Farhana and her three children. **Rafi** is diagnosed, with three months of records. **Nuha** had a low-concern screening. **Ayaan** had a high-concern screening and has no diagnosis yet. |
| **Doctor** | `doctor@demo.bd` | Dr. Tanvir Ahmed: the screening review queue, Rafi's clinical profile (he is on Rafi's care team), and counselling sessions. |
| **Teacher** | `teacher@demo.bd` | Nasrin Sultana, Rafi's special-school teacher: the education view of his profile and his logs. `teacher2@demo.bd` has a request waiting for the parent's approval. |
| **Admin** | `admin@demo.bd` | Specialists, the review panel, notices to parents (in the app and by SMS), and counselling payments. |

**Tip:** the login is per browser. Use a normal window for the parent and a private (incognito)
window for the doctor, teacher or admin.

### A 10-minute tour

**1. A parent screens their child** (parent, normal window)

1. Sign in as the parent, then open <https://shohojatri.vercel.app/en/home?demo=1>.
   `?demo=1` turns on **demo mode** for this browser: the camera games replay a recorded sample
   session, so you need no camera and no child.
2. Tap **Rafi's** card. A follow-up screening is waiting with the 20 questions already answered,
   and it opens at the games. (If someone else has finished it, start a **New screening** for any
   child.)
3. Tap **Play the demo games**. The games (calling their name, look where I point, copy me, look
   and watch, free play) each replay in a few seconds.
4. Tick **Yes, a panel doctor may review this screening**, then **Send to a doctor**. The parent
   now sees *Waiting for the doctor*. There is no score: a parent never sees one.

**2. A doctor reviews and signs** (doctor, private window)

1. Sign in as the doctor and open **Reviews**. Pick the newest screening and tap **Claim and
   review**.
2. The measurements and the parent's answers sit beside the **AI draft**: a concern level and a
   0–100 score that only clinicians see.
3. Confirm or change the level of concern, write the findings in your own words (starter templates
   help), then **Review and sign** → **Sign and send to the parent**. The report now carries the
   doctor's name and registration number.

**3. The parent reads the result** (parent window)

1. Reload. A notification says the result is ready. It shows the doctor's level, *What the doctor
   saw*, *What went well* and the doctor's signature. There is no number anywhere.
2. Tap **Share the report with a doctor** → **Make a link**, and open the link in the private
   window. The read-only report opens without a login, and the link expires.

**4. Long-term support** (parent window)

1. Open **Rafi** → **Timeline**: three months of entries from his parent, his teacher and his
   doctor. **Explain this to me** rewrites any entry in plain words.
2. **Care team** shows who can see Rafi's record, including a teacher's request waiting for
   approval. The parent approves or revokes access.
3. Open **Chat** (Shohojatri AI) and tap **Make a status report for Rafi**. Each line cites the
   record entry it came from. Ask it anything else about Rafi: it answers only from his record and
   says when the record doesn't know.

**5. Talk to a doctor** (parent window)

Home → **Talk to a doctor** → Dr. Tanvir Ahmed → pick a time → say what it's about → **Before you
book**. This screen lists everything the parent agrees to: the doctor's fee, that the call is
never recorded, and the ৳10 booking charge. The charge comes from Banglalink mobile balance
through AppLink and counts toward the doctor's fee.

The demo parent has no phone number on the account, so their booking costs nothing: it uses a
leftover ৳10 credit if there is one, otherwise the charge is waived (one upcoming free booking at a
time).

> **On an account with your own Banglalink (019/014) number, the payment is real.** Connecting the
> number subscribes it to the ShohoBD service at **৳1.39 a day** until you text `sjbd STOP` to
> 21213, and **Agree and pay ৳13.90** (the ৳10 plus VAT and tax) charges your balance. Every
> screen shows the cost before anything is sent.

**6. Teacher and admin** (private window)

- **Teacher:** sign in as `teacher@demo.bd` and open Rafi. A teacher sees the education side of his
  profile and can add logs, and only because the parent approved them.
- **Admin:** sign in as `admin@demo.bd`. **Specialists** onboards doctors and puts them on the
  review or counselling panel. **Review panel** shows the queue and how long screenings have been
  waiting. **Messages** writes a notice to parents: **Check who gets it** shows who receives it in
  the app, who by SMS, and why the rest don't. **Counselling** shows bookings and ৳10 charges.
  Please leave the demo accounts active, and don't send SMS notices: they reach real phones.

---

## What makes it different

These rules are built into the code and its tests, not only into the copy.

| Rule | How it holds |
|---|---|
| **The app never diagnoses.** | The AI only drafts. Every result a parent sees has been confirmed or overridden, written up and signed by a named doctor on the panel, with their registration number. Until then the result is *Pending*. |
| **A parent never sees a score.** | The 0–100 draft score is for clinicians only. The parent-facing types have no score field, so a leak is a compile error, and `tests/test_no_score_leaks.py` checks every parent-reachable surface, the LLM prompt included. |
| **Video leaves the phone only with the parent's yes.** | The camera and microphone are processed in the browser into numbers (where the child looked, how fast they turned to their name, how they moved). Short clips of the games reach the doctor only if the parent ticks a separate, optional question. Clips go to a private bucket, can be played only by the doctor reviewing that screening, and are deleted 30 days after signing. |
| **The parent owns the record.** | Teachers and specialists see a child only after the parent approves their request, and the parent can revoke it at any time. Every read or write by someone other than the parent is audit-logged. A reviewing doctor sees only the one screening they claimed. |
| **The AI stays inside the record.** | The assistant answers only from the child's record and a curated activity library, and cites its sources. It never changes, starts or stops medication, and it sends urgent concerns to a professional. |
| **Bangla first.** | Bangla is the default language, with Bangla digits and natural, spoken Bangla copy. Every string exists in Bangla and English. |

---

## How it works

### Screening

```
Parent's phone                 Shohojatri API                 Panel doctor
──────────────                 ──────────────                 ────────────
20 questions ────────────────▶ answers
camera games
 └▶ MediaPipe, in the browser
    └▶ measurements ─────────▶ Python scoring engine
                               └▶ AI draft ─────────────────▶ claims it from the queue,
                                  (level + score)             reads it beside the measurements
optional game clips ─────────▶ private bucket ──────────────▶ watches the clips
(only with the parent's yes)                                  confirms or overrides the level,
                                                              writes the findings, signs
doctor's level and words, ◀─── signed report ◀───────────────┘
share link, referral sheet
```

1. **Questions.** The parent adds the child, agrees to how the data is used, and answers 20 simple
   questions about how the child communicates, plays and responds.
2. **Games.** The child plays short games while the parent stays beside them. MediaPipe runs face
   and pose tracking and a sound classifier in the browser, and only the measurements are sent to
   the server.
3. **The AI draft.** A pure-Python scoring engine (`apps/api/app/scoring/`, numpy and scipy, no
   I/O, fully unit-tested) detects events in the measurements, combines them with the answers into
   a 0–100 developmental concern score, and maps it to **Low / Moderate / Elevated / High**, with a
   confidence level and red flags. Thresholds live in one config file.
4. **The doctor.** A doctor on the review panel claims the screening from a shared queue, reads the
   measurements beside the draft, confirms or changes the level, writes the findings and signs.
   The signature (name, registration number, specialty, organisation) is fixed onto the report at
   that moment.
5. **The parent.** The parent reads the doctor's level and words, strengths beside concerns, and
   can share the report on an expiring link or print a referral sheet for a specialist.

### Companion

- **One record per child.** Each child has a **Child ID** (e.g. `SJ-7K3QX`) and a QR code. A
  teacher or specialist uses it to request access, and the parent decides.
- **Logs from everyone on the care team:** observations, progress, clinical notes, documents and
  prescriptions. Anything the AI extracts from a document is shown to the user to confirm before
  it is saved.
- **A care plan** with therapy schedules, reminders and home activities from a curated library.
- **The context engine.** After every change, an LLM rebuilds a structured, source-referenced
  picture of the child. The chat, the dashboard summary and the status report all use it.

### Talk to a doctor (counselling)

- A parent books a short call (20 minutes in the demo) with a doctor on the counselling panel.
- The **৳10 booking charge** is taken from the parent's Banglalink balance through AppLink CaaS,
  and counts toward the doctor's fee. AppLink has no refund API, so the ৳10 becomes a **credit**
  if the doctor cancels or misses the call, the call fails, or the parent cancels 6 or more hours
  ahead.
- The call runs on **LiveKit**, voice first, and is **never recorded**: the join token allows
  talking and nothing else.
- The doctor sees a summary of the child only if the parent chose to share it. The doctor's
  session note joins the child's timeline only if the parent adds it.

---

## Banglalink AppLink integration

Most of the people Shohojatri serves are parents on a phone. AppLink lets the app reach them
through the one thing every parent has, a mobile number.

| Flow | Where in the app | AppLink APIs |
|---|---|---|
| **Password reset by SMS** | Login → **Forgot password?** | OTP request and verify (to connect a number), SMS send |
| **Notices from the team** (e.g. a free screening camp in Sylhet) | Admin → **Messages**; parent → Settings → **Messages from Shohojatri** | SMS send, delivery reports, SMS receive (`sjbd STOP` to 21213) |
| **৳10 booking charge for a call** | Home → **Talk to a doctor** | CaaS direct debit, CaaS OTP verify, charging notification |

How the integration is built:

- **One gateway.** Every AppLink call goes through `apps/api/app/applink/client.py`. The
  credentials live in server environment variables and never reach the browser.
- **A fixed server address.** AppLink accepts calls only from an allowlisted IP, which is why the
  API runs on a DigitalOcean Droplet with a fixed IPv4 address.
- **No retries.** Each SMS, code or charge costs the subscriber, so a failure is reported and never
  silently repeated. Outcomes are read from `statusCode` in the response body, not the HTTP status.
- **Only the charging notification confirms a payment.** A booking is confirmed only when AppLink's
  callback reports the full ৳10 paid, and the same charge can never be taken twice.
- **Costs and consent come first.** Banglalink numbers (019/014) are checked locally before any
  call. Every screen that sends an SMS or a charge says what it costs first, and SMS notices go
  only to parents who switched them on.
- **Secured callbacks.** Callback URLs carry a secret and answer 404 without it. Phone numbers are
  never logged.
- **It works without AppLink.** With no credentials, password reset by SMS is hidden, notices are
  delivered in the app only, and bookings are free.

Details: `docs/COMPANION_SPEC.md` §3.1.1, §17 and §18, `docs/COUNSELLING_SPEC.md` §4–§5, and
`docs/DEPLOY.md`, "SMS and OTP".

---

## Architecture

```
browser
   │ https
   ▼
Vercel: the Next.js web app
   │ /api/v1/* rewrite
   ▼
┌──── DigitalOcean Droplet (sgp1), fixed IPv4 ───────┐
│  Caddy :443 ──▶ FastAPI :8000 ──▶ Postgres         │
└────────────────────┬───────────────────────────────┘
                     ├──▶ OpenAI              app/ai/llm.py
                     ├──▶ Banglalink AppLink  app/applink/client.py
                     ├──▶ Cloudflare R2       app/storage/client.py
                     └──▶ LiveKit             app/calls/client.py
```

The browser only ever talks to the Vercel domain, so the auth cookies stay first-party. Each
outside service has exactly one module that calls it, and the app runs without any of them.

| Layer | Stack |
|---|---|
| **Web** (`apps/web`) | Next.js 16 (App Router) and React 19, TypeScript (strict), Tailwind CSS 4 on the design tokens, next-intl (`bn` default, `en`), TanStack Query, react-hook-form and zod, MediaPipe Tasks (face, pose and audio, loaded only on screening routes), livekit-client (loaded only on the call screen), an installable PWA (Serwist) |
| **API** (`apps/api`) | Python 3.12, FastAPI, SQLAlchemy 2 and Alembic, Pydantic 2, numpy and scipy for scoring, OpenAI SDK, argon2 passwords, JWT access and refresh tokens in httpOnly cookies |
| **Data** | SQLite locally, Postgres in production. Clips in any S3-compatible bucket (Cloudflare R2), presigned with a stdlib SigV4 signer (no boto3) |
| **Hosting** | Vercel for the web app. A DigitalOcean Droplet runs Docker Compose with Caddy, the API and Postgres. GitHub Actions tests and deploys the API on every push to `main` |

The TypeScript API client is generated from FastAPI's OpenAPI schema (`pnpm gen:api`), so request
and response types are never written twice.

### Repository layout

```
├── apps/
│   ├── web/                  Next.js app
│   │   ├── messages/         bn.json, en.json (every user-facing string)
│   │   └── src/
│   │       ├── app/[locale]/ routes by role: (auth) (parent) (child) (reviewer) (specialist)
│   │       │                 (teacher) (counselling) (admin) (reports) share/
│   │       ├── components/   ui/ primitives and feature folders
│   │       └── lib/          api/ (generated client), cv/ (MediaPipe capture and features),
│   │                         reviews/, counselling/, calls/, screening/, i18n/
│   └── api/                  FastAPI app
│       ├── app/
│       │   ├── routers/      one router per area (auth, children, screenings, reviews, chat, …)
│       │   ├── scoring/      pure scoring engine and config.yaml
│       │   ├── ai/           llm.py, prompts/, context_engine.py, retrieval.py
│       │   ├── applink/      the AppLink gateway
│       │   ├── storage/      the video bucket and presigning
│       │   ├── calls/        LiveKit join tokens and webhooks
│       │   ├── jobs/         purge_clips, settle_sessions (cron)
│       │   └── seed/         demo data, questionnaire, activity library
│       ├── alembic/          migrations
│       └── tests/            pytest
├── deploy/droplet/           Caddy, compose file, setup, deploy and backup scripts
├── design/                   Claude Design handoff (read-only reference)
├── docs/                     product specs, deployment, demo script, open questions, changelog
├── scripts/                  smoke_test.py, try_chat.py (checks against a running deployment)
└── docker-compose.yml        web and API, for running everything locally
```

---

## Run it locally

### Quickest: Docker

```sh
cp .env.example .env        # optional: set JWT_SECRET, and OPENAI_API_KEY for the AI features
docker compose up --build
```

The web app is on <http://localhost:3000> and the API on <http://localhost:8000> (interactive docs
at `/docs`). The demo accounts above are seeded on start, with the same password.

### Without Docker

You need **Python 3.12** with [uv](https://docs.astral.sh/uv/), and **Node 22** with pnpm
(`corepack enable` picks the version in `package.json`).

```sh
# API, on http://localhost:8000
cd apps/api
cp .env.example .env              # optional: every variable has a working default
uv sync
uv run alembic upgrade head
uv run python -m app.seed         # demo accounts and children (idempotent)
uv run uvicorn app.main:app --reload
```

```sh
# Web, on http://localhost:3000 (forwards /api/v1/* to http://localhost:8000)
cd apps/web
pnpm install
pnpm dev
```

The first `pnpm dev` downloads the MediaPipe models once and checks their hashes. After that the
app runs offline. Open <http://localhost:3000>, sign in as `parent@demo.bd` / `demo1234`, and add
`?demo=1` to any parent page to replay the games without a camera.

**Reset the demo data:** stop the API, delete `apps/api/shohojatri.db`, then run the migration
and seed commands again.

### Optional services

The app runs with none of these. Each one switches on a feature, configured in `apps/api/.env`
(see `apps/api/.env.example` for every variable):

| Feature | Variables | Without them |
|---|---|---|
| AI: chat, status report, context engine, "Explain this to me" | `OPENAI_API_KEY`, `OPENAI_MODEL` | The chat says AI isn't set up, and context updates wait in a queue |
| SMS: password reset, notices, the ৳10 charge | `APPLINK_APPLICATION_ID`, `APPLINK_PASSWORD`, `APPLINK_WEBHOOK_SECRET`, `APPLINK_CAAS_ENABLED` | Password reset by SMS is hidden, notices stay in the app, and bookings are free |
| Video clips for the doctor | `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | No video is offered, and the doctor reviews measurements only |
| Calls with a doctor | `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` | **Talk to a doctor** is hidden |

AppLink accepts calls only from its allowlisted server address, so on your own machine every
AppLink call fails with `E1303`. Set `OTP_DEMO_MODE=true` to show the reset code on screen instead
of sending it.

---

## Tests and checks

```sh
# API
cd apps/api
uv run pytest                                              # everything
uv run pytest tests/test_scoring_*.py --cov=app/scoring    # the scoring engine, with coverage
uv run ruff check .

# Web
cd apps/web
pnpm lint && pnpm typecheck
pnpm test:cv     # browser maths: camera features, SMS segment counts (Node's test runner)
pnpm gen:api     # regenerate the API client from a running API on :8000
```

The API tests cover the scoring engine (clear-response, no-response and noisy sessions), every
role against every child endpoint, the review state machine, the context engine's merge rules (with
the LLM mocked), the AppLink client and callbacks, CaaS charging, and the guarantee that no
parent-facing surface carries the draft score.

Against a running deployment (Python 3.10+, no packages needed):

```sh
python scripts/smoke_test.py https://shohojatri.vercel.app   # health, login, a demo screening, reports, a share link
python scripts/try_chat.py https://shohojatri.vercel.app     # 8 sample chat questions, with timings
```

The smoke test signs in as the demo parent, runs a screening, then deletes it again. It never
sends a real SMS or charge.

---

## Deployment

- **Web:** Vercel builds `apps/web` on every push. `API_ORIGIN` points the `/api/v1` rewrite at the
  API.
- **API and database:** a DigitalOcean Droplet runs Caddy, the API and Postgres with Docker
  Compose. On every push to `main` that touches `apps/api/` or `deploy/droplet/`, GitHub Actions
  runs the tests and, if they pass, redeploys over SSH. The API migrates and re-seeds the demo on
  start (idempotent).
- **Jobs (cron on the Droplet):** nightly clip deletion, counselling housekeeping every 5 minutes,
  and a nightly database backup.

Step-by-step setup, environment, backups and abuse limits: [`docs/DEPLOY.md`](docs/DEPLOY.md).

---

## Documentation

| Document | What's in it |
|---|---|
| [`CLAUDE.md`](CLAUDE.md) | Product rules, architecture and coding conventions. Read it before changing anything. |
| [`docs/SCREENING_SPEC.md`](docs/SCREENING_SPEC.md) | The questionnaire, the camera games, the scoring engine, the review workflow and the reports |
| [`docs/COMPANION_SPEC.md`](docs/COMPANION_SPEC.md) | Roles and access, logs, the context engine, the chatbot, reminders, campaigns and CaaS |
| [`docs/COUNSELLING_SPEC.md`](docs/COUNSELLING_SPEC.md) | Calls with a doctor: booking, the ৳10 charge, credits and the call |
| [`docs/DEPLOY.md`](docs/DEPLOY.md) | Hosting on Vercel and a DigitalOcean Droplet, step by step |
| [`docs/DEMO_SCRIPT.md`](docs/DEMO_SCRIPT.md) | A 5-minute live pitch, click by click |
| [`docs/OPEN_QUESTIONS.md`](docs/OPEN_QUESTIONS.md) | Clinical, product and operator questions still open |
| [`docs/CHANGELOG.md`](docs/CHANGELOG.md) | What was built in each phase |
| [`PROMPTS.md`](PROMPTS.md) | The phase-by-phase build plan |
| [`design/`](design/) | The Claude Design handoff: tokens, components and screens |

If the code and a spec disagree, the spec wins. A change of decision updates the spec in the same
commit.

---

## Status and honest limitations

Shohojatri is a **proof of concept**. Before any real-world use:

- **The scoring is uncalibrated.** Weights, thresholds and items are heuristic placeholders, and
  there are no sensitivity or specificity claims. It needs calibrating against Bangladeshi clinical
  data, and comparing with a validated instrument that has a Bangla version.
- **The measurements depend on conditions.** Lighting, camera angle, the child's mood and the phone
  all affect them, which is why each measurement carries a quality check and a confidence level.
- **The signature is attribution, not cryptography.** It records which named doctor took
  responsibility. There is nothing to verify it against.
- **There is no reviewer service level.** With nobody on the panel, a parent waits, and the pending
  screen says so honestly.
- **The sample data is fictional.** The demo's doctors, schools and specialist directory are
  invented and labelled "Sample".
- **SMS has a running cost.** Connecting a number subscribes it to ShohoBD at ৳1.39 a day. Whether
  that is acceptable for real parents is an open question (`docs/OPEN_QUESTIONS.md`).
