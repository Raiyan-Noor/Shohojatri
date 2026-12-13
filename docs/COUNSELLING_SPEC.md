# Counselling Sessions — Specification

Version: `counselling-1.0` (built 2026-12-07, phases C1–C5; C0's phone spike and C6 not done). A parent books a short remote session with a
doctor on the Shohojatri counselling panel, pays a **৳10 scheduling charge** from their Banglalink
balance, and talks to the doctor by audio (video if they choose) in the browser. The ৳10 is
**credited against the doctor's fee**, which the parent pays the doctor directly.

Build plan: `PROMPTS.md`, phases C0–C6. Undecided items are in `docs/OPEN_QUESTIONS.md` #31–#36,
each with the default this spec uses until it is answered.

---

## 1. What this is and is not

- **Is:** a scheduled, one-to-one conversation between a parent and a named, registered doctor,
  about the parent's child. The doctor speaks in their own words; CLAUDE.md rule 1 binds the app
  and its AI, not the doctor (same as the signed screening review).
- **Is not:** an emergency service (the booking and call screens carry the 999 line), a
  prescription service (no e-prescription in the POC), or recorded. **Nothing about a call is
  stored except who joined and when.**
- **Money the app handles:** only the ৳10 scheduling charge (COMPANION_SPEC §18). The doctor's
  fee is paid to the doctor outside the app (#32); the app shows how much is left to pay.

## 2. The counselling panel

A **counsellor** is a specialist an admin puts on the counselling panel — `users.counsellor_since`,
a timestamp like `panel_reviewer_since`, with the same precondition: a registration number, shown to the parent
before booking and printed on the session note. The two panels are independent.

Each counsellor has:
- **Fee** (BDT, whole taka): **৳0, or at least ৳10** — a paid fee smaller than the ৳10 credited
  against it would make no sense. Set by admin at onboarding, editable by the counsellor,
  **snapshotted on the booking**, so a later change never alters a booked session.
- **Taking bookings** on/off: the counsellor's own pause switch, without leaving the panel.
- **Session length:** 20, 30 or 45 minutes (default 20).
- **Languages:** বাংলা, English, or both.
- **Weekly availability:** blocks per weekday in Bangladesh time (Asia/Dhaka, no DST), split into
  slots of the session length. **Time off:** date ranges that remove slots.

A counsellor with a ৳0 fee runs free sessions: no scheduling charge, because there is no fee to
credit it against.

Taking a counsellor off the panel cancels their upcoming sessions as `cancelled_by_counsellor`,
so every ৳10 goes back as a credit, and they lose access to their bookings at once.

## 3. Booking

### 3.1 Who can book
A **parent**, for one of their own children. Teachers and specialists cannot book. A parent may
hold at most **one booking in `held`** and **3 upcoming confirmed** bookings across all
counsellors, of which at most **1 waived** (§4.3): a free booking costs nothing to miss.

### 3.2 Flow
1. **Pick a counsellor:** name, specialty, organisation, registration number, languages, fee,
   "you pay the doctor ৳X after booking", next free slots.
2. **Pick a slot:** offered from 2 hours ahead to 14 days ahead.
3. **Say what it's about:** free text in the parent's words (optional, ≤ 1000 chars), stored as
   written and shown only to that counsellor and the parent.
4. **Choose whether to share a brief of the child's record** (§6). Off by default.
5. **Consent and price:** the consent screen (§8), the ৳10, and the credit and cancellation rules
   (§5) in plain words, all before any OTP.
6. **Pay:** see §4. The slot is held while the payment completes.
7. **Confirmed:** both sides are notified in the app; the parent gets an in-app reminder 1 hour
   and 15 minutes before (no SMS, OPEN_QUESTIONS #23). The reminders are notifications sent by
   the every-5-minutes job (§7.4), not schedule items: the schedule (COMPANION_SPEC §8, B12) is
   not built yet. A job that misses the hour mark sends only the 15-minute one.

The parent's "about" text, the fee and the amount charged now are all on the consent screen;
the request carries `fee_shown` and `amount_shown`, and a fee or amount that changed in between
is refused (`counselling_fee_changed`, `caas_amount_changed`), never charged.

### 3.3 States
```
held ──(paid | credit used | waived)──▶ confirmed ──▶ completed
  │                                         ├──▶ cancelled_by_parent
  └──(hold lapses)──▶ expired               ├──▶ cancelled_by_counsellor
                                            ├──▶ no_show_parent
                                            ├──▶ no_show_counsellor
                                            └──▶ interrupted
```
A slot is taken while a booking on it is `held` or `confirmed`. One active booking per
counsellor per start time, enforced by a partial unique index, not by a read-then-write check.

## 4. The ৳10 scheduling charge

### 4.1 The product
`counselling_booking`, ৳10.00, in `app/core/caas_products.py`. Everything in COMPANION_SPEC §18
applies unchanged: the amount the parent was shown is sent back, `charged` is the only state that
counts, nothing is ever retried, the number is stored only as a hash.

### 4.2 How a booking is paid, in order
1. **An available credit** (§5) is used. No charge, no OTP.
2. **Otherwise the CaaS charge.** It goes to the parent's AppLink id (COMPANION_SPEC §3.1.1), so
   a parent not yet connected is shown the connect step on the consent screen, and the booking
   API refuses with `409 sms_not_connected` before any slot is held. `POST /counselling/bookings`
   creates the `held` booking *and* starts the debit. Because a connected number is subscribed to
   ShohoBD, AppLink charges it **at once, with no OTP** (debit answers `S1000` without a
   `requestCorrelator`, seen live 2026-12-13): the charge is `submitted` and the booking page waits
   for Banglalink. Only if a debit answers `P1003` does the parent enter an OTP, through the
   existing `POST /payments/{id}/verify`. Either way the booking confirms when the charging
   notification makes the charge `charged`. So the consent screen (§8) is the parent's only
   confirmation (enough, by the product owner's decision, OPEN_QUESTIONS #39), and it names Banglalink's total: **৳13.90** with VAT and tax for the ৳10 (the
   operator's SMS, 2026-12-13; it moves with the tax rate). Credits and the fee left to pay
   the doctor stay in ৳10.
3. **Otherwise the charge is waived** (§4.3).

### 4.3 When the charge is waived
- The parent's number isn't Banglalink (019/014), or they have no number on the account.
- `APPLINK_CAAS_ENABLED=false`, including every demo and local deploy.
- The counsellor's fee is ৳0.

The booking confirms straight away with `payment = waived` and the reason stored. The lower limit
on upcoming bookings (§3.1) stands in for the no-show deterrent. Whether non-Banglalink parents
should book free at all is OPEN_QUESTIONS #33.

### 4.4 The hold
A `held` booking keeps its slot for **15 minutes**, extended while its charge is `submitted` or
`unknown` (waiting for AppLink's notification), but never past 30 minutes. If the hold lapses
first, the booking becomes `expired` and the slot is freed. A charge that fails (insufficient
balance, a lapsed code, a partial payment) ends the hold at once. Holds are released lazily
whenever slots or bookings are read, as well as by the job, so a slot never stays blocked because
cron didn't run. **A charge that settles after its booking expired becomes an available credit**
— the parent is told so, never charged twice to rebook. A parent who leaves the payment
("cancel" while `held`) expires the booking the same way.

## 5. Credits: what happens to the ৳10

A `charged` charge creates exactly **one credit** of ৳10 for the parent. The credit, not the
charge, follows the booking, which is what makes "adjusted against the doctor's fee" and "no
refund API" both workable.

| Booking ends as | The credit |
|---|---|
| `completed` | **applied** — the parent pays the doctor the fee minus ৳10 |
| `cancelled_by_parent` ≥ 6 hours before | back to **available** |
| `cancelled_by_parent` < 6 hours before | **forfeited** |
| `no_show_parent` | **forfeited** |
| `cancelled_by_counsellor`, `no_show_counsellor`, `interrupted` | back to **available** |
| `expired` (charge settled late) | **available** |

Credit states: `held` (tied to a booking) → `applied | available | forfeited`. A credit is applied
at most once; a charge produces at most one credit (unique on `charge_id`). Credits do not expire
during the pilot (#34). An admin can return a forfeited credit to available (audit-logged), which
is how disputes are settled.

**The fee display.** On a confirmed booking the parent sees "Doctor's fee ৳500 · paid at booking
৳10 · pay the doctor ৳490" (or the full fee when waived); the counsellor sees "collect ৳490". The
app records nothing about the fee being paid.

**Settlement with doctors** is outside the app (#31). The admin statement (§9) lists, per
counsellor per month, the sessions where a ৳10 credit was applied, so whatever is agreed can be
paid from it.

## 6. What the counsellor can see

A counsellor has **no `AccessGrant`** from booking, never appears in the Care team tab, and
`resolve_access()` returns `None` for them, so every `/children/{id}` route 404s — the same
structural rule as the panel reviewer (CLAUDE.md rule 5, SCREENING_SPEC §8). Their reach is:

- **Always:** the child's first name and age in months, and the parent's "what it's about" text.
- **Only if the parent ticked "share a brief":** one read-only **session brief**, a snapshot taken
  when the booking confirms — profile basics, the diagnosis summary, the parent's whole
  characteristics questionnaire (communication, strengths, triggers, calming, senses, daily
  living, current support, health and medicines, family goals), the active care-plan goals, and
  the latest **signed** screening result (class, the reviewer's words and who signed; never the
  draft score — `SessionBriefOut` has no field for it, and `test_no_score_leaks.py` checks it).
  Readable while the booking is going ahead or has happened, until 24 hours after the session
  ends; never for a cancelled one. Every read is audit-logged (`session_brief:<id>`) and shows
  in the parent's activity feed.

A counsellor opening a booking, joining its call, correcting its outcome or writing its note is
audit-logged against the child too (`counselling:<id>`, `session_note:<id>`).

### 6.1 The summary and Shohojatri AI on the counsellor's screens
The session page and the call screen show the shared brief inline, in a panel with two tabs,
**Summary** and **Shohojatri AI** (on the call screen: a second column on a laptop, under the
controls on a phone). Without a shared brief the panel says so and offers nothing to read.

Shohojatri AI answers the counsellor's questions **from the brief and the parent's reason for
booking only** — the counsellor's own reach, through the same check as reading the brief, and
closing with it. It follows `safety.md`: it never diagnoses, never advises on medicines, and
there is no score for it to repeat. **Nothing of the conversation is stored**: the browser keeps
it in memory and sends the last 12 messages with each question. Each question is audit-logged
(`session_brief_ai:<id>`, action `use`) and shows in the parent's activity feed. Without an
OpenAI key the summary still shows and the AI tab says it is off.

A counsellor who should follow the child afterwards asks for access with the Child ID like any
specialist (COMPANION_SPEC §3.1).

## 7. The call

### 7.1 Technology
WebRTC through **LiveKit** (open source). The pilot uses **LiveKit Cloud**; the same client and
tokens work against a self-hosted server on its own Droplet later (phase C6). All LiveKit calls go
through `apps/api/app/calls/client.py`; join tokens are HS256 JWTs minted with the API secret
(PyJWT, no SDK). Without `LIVEKIT_*` configured the app runs and **the whole counselling feature
is hidden**: booking a session that can't be joined would only waste the parent's money.

### 7.2 Joining
- `POST /counselling/bookings/{id}/join` answers `{url, token}` only to the booking's parent or
  counsellor, and only from **10 minutes before the start to 15 minutes after the end**. The
  token expires with that window.
- The room name is random per booking and carries no child or user id. The two identities are
  just `parent` and `counsellor`; LiveKit allows one participant per identity, so a room never
  holds more than the two. Display names are the doctor's name and "Parent of <child>"; each
  screen labels the other side itself, in the viewer's language.
- The token grants publishing audio and video and nothing else: no recording or egress, no
  data channel in the POC.

### 7.3 Built for Bangladeshi mobile data
- **Audio first.** Both sides join with the microphone on and the **camera off**; either can turn
  the camera on. Video is capped at 360p with adaptive streaming.
- The pre-join screen says what the call will cost in data: roughly **10 MB for 20 minutes of
  audio, 100–150 MB with video**, which may cost more than the ৳10.
- **In-app browsers** (Facebook, Messenger) often block the camera and microphone. Pre-join
  detects them and shows "open in Chrome" with a copyable link.
- Pre-join has a mic and speaker check. In the call: mute, camera on/off, switch camera, end,
  a connection-quality indicator and a visible "reconnecting…" state.
- `livekit-client` is loaded lazily, only on the call route.

### 7.4 Attendance and the outcome
LiveKit's webhooks (`POST /calls/webhook`, signed with the API secret; unsigned or forged calls
are refused) record `joined`/`left` per participant into `call_events`, idempotent on LiveKit's
event id. After the join window closes, `python -m app.jobs.settle_sessions` (cron, like
`purge_clips`) decides the outcome:

| Who joined | Overlap | Outcome |
|---|---|---|
| both | ≥ 5 min | `completed` |
| both | < 5 min | `interrupted` |
| counsellor only | — | `no_show_parent` |
| parent only, or neither | — | `no_show_counsellor` |

The job is `python -m app.jobs.settle_sessions`, every 5 minutes; it also releases lapsed holds
and sends reminders. A join with no matching leave lasts until the window closes.

Within 24 hours of the outcome either side can **report a problem** (kept on the booking, shown
to the admin in the statement; each side sees its own). The counsellor can turn `interrupted`
into `completed` (the call did happen) or `no_show_parent` into `interrupted` (technical
trouble), with the credit following §5. Nothing the parent reports changes the outcome on its
own. A credit the parent has already used for another booking stays with that booking.

## 8. Consent (shown before the charge)

In plain Bangla/English: who the doctor is (name, registration number); that the call is
**not recorded** and nothing but join and leave times is kept; that audio and video travel
through LiveKit's servers (region named only when calls are pinned to it) encrypted in transit (#36); that camera is optional;
that this is not an emergency service (999); the ৳10 and Banglalink's ৳13.90 total with VAT and
tax (§4.2), the credit and cancellation rules, and the
fee left to pay the doctor. Stored as `consent_at` on the booking.

## 9. After the session

- **Session note.** The counsellor writes a note in their own words (≤ 4000 chars), once the
  session has started, editable for 7 days, with their name, registration number, specialty and
  organisation snapshotted like a signed review. The parent is notified and sees it on the
  booking. **No AI writes or edits it.**
- **Adding it to the record is the parent's choice.** "Add to Rafi's timeline" turns it into a
  log of type `counselling_note`, authored by the counsellor, dated at the session, with the
  visibility the parent picks; from there the context engine and chatbot can use and cite it like
  any other log. Not added = not in the record. Once added the note is locked: the record is
  append-only. Nobody can type a `counselling_note` into the timeline by hand.
- **Admin:** the counselling panel (add/remove, fee), a monthly statement per counsellor
  (sessions, outcomes, credits applied), a list of CaaS charges and their states (which also
  closes the COMPANION_SPEC §18.4 gap), and returning a forfeited credit.

## 10. Data model (SQLAlchemy)

Migration `b7d2c9e41f06`.

```
users.counsellor_since             timestamp, admin-set; requires role specialist + registration_no
counsellor_profiles                user_id PK, fee_bdt, session_minutes, languages, active
counsellor_availability            id, counsellor_id, weekday (Mon 0 … Sun 6), start_local, end_local
counsellor_time_off                id, counsellor_id, starts_at, ends_at
counselling_bookings               id, parent_id, child_id, counsellor_id, starts_at, ends_at,
                                   state, reason_text, share_brief, brief_json (snapshot),
                                   fee_snapshot, payment (credit|charge|waived), waived_reason,
                                   charge_id unique, room_name unique, hold_expires_at,
                                   consent_at, confirmed_at, cancelled_at, outcome_at,
                                   reminded_60_at, reminded_15_at, problems_json,
                                   created_at, updated_at
                                   partial unique (counsellor_id, starts_at)
                                     where state in (held, confirmed)
booking_credits                    id, parent_id, amount, charge_id unique null, state,
                                   booking_id (the booking it is, or last was, tied to),
                                   created_at, updated_at
call_events                        id, booking_id, event_id unique, kind, participant, at
counselling_notes                  booking_id PK, author_id, text, author snapshot
                                   (name, registration_no, specialty, organisation),
                                   timeline_log_id, created_at, updated_at
logs.type                          + counselling_note
```

The booking has no `credit_id` (the credit points at the booking instead, which avoids a cycle)
and no `cancelled_by` (the state says who).

## 11. API

```
GET  /counselling/counsellors                           parent; hidden without LIVEKIT_*
GET  /counselling/counsellors/{id}/slots?from=&to=
POST /counselling/bookings {counsellor_id, child_id, starts_at, reason, share_brief,
                            amount_shown}               → 201 {booking, payment}
GET  /counselling/bookings                              own (parent or counsellor)
GET  /counselling/bookings/{id}                         own; 404 otherwise
POST /counselling/bookings/{id}/cancel
POST /counselling/bookings/{id}/join                    → {url, token} inside the window
POST /counselling/bookings/{id}/report-problem {text}    either side, within 24 h of the outcome
POST /counselling/bookings/{id}/correct {outcome}       counsellor, the two corrections (§7.4)
GET  /counselling/counsellors/{id}/terms                parent; how a booking would be paid now
GET  /counselling/bookings/{id}/brief                   counsellor, share_brief, window
POST /counselling/bookings/{id}/brief/chat {message, locale, history}  counsellor, as /brief; SSE
PUT  /counselling/bookings/{id}/note                    counsellor
POST /counselling/bookings/{id}/note/add-to-timeline {visibility}   parent
GET  /counselling/credits                               parent
GET|PUT /counselling/me/profile | /me/availability | /me/time-off   counsellor
POST /calls/webhook                                     LiveKit, signed
GET  /admin/counselling/counsellors                     every active specialist, on the panel or not
PUT  /admin/users/{id}/counsellor {on, fee_bdt}
GET  /admin/counselling/statement?month=YYYY-MM         Bangladesh months; per counsellor + bookings
GET  /admin/payments
POST /admin/counselling/credits/{id}/restore
```
Paying uses the existing `POST /payments/{id}/verify` and `GET /payments/{id}`. A charge that
settles calls a per-product handler (`caas.on_charged`), so `core/caas.py` stays unaware of
bookings. The `counselling_booking` product is not sold on its own: `GET /payments/products`
doesn't list it and `POST /payments/mobile` refuses it.

`GET /client-config` carries `counselling_available` and `counselling_region`. The admin routes
work without LiveKit, so the panel can be set up before calls are switched on.

## 12. Env

`LIVEKIT_URL` (wss://…), `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` — all three or none (production
refuses half, and a URL that isn't wss://), plus `LIVEKIT_REGION`, the words the consent screen
uses for where the call goes. In `apps/api/.env.example` and `deploy/droplet/.env.example`. The
web app receives only the URL and a token, per call, from the API. Setup: docs/DEPLOY.md,
"Counselling calls".
