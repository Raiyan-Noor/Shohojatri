# Demo video — 2:00, English, AppLink live

A recorded product film, not a live pitch (that's `DEMO_SCRIPT.md`). The story is **one child,
one record**: a worried parent → a screening → a doctor signs → the report → the AI that knows
the child → **a booking paid from the Banglalink balance, with the SMS arriving on a real phone**.

About 275 words of voiceover, so it fits in 2:00 at a calm pace with room to breathe.

---

## Before you record

### 1. Film on the Droplet, not localhost

AppLink only accepts calls from the allowlisted Droplet IP. From your laptop every SMS and
charge fails with `E1303`. Record against `https://shohojatri.vercel.app` with the Droplet API,
and check that its env has these set:

| Variable | Why |
|---|---|
| `APPLINK_APPLICATION_ID`, `APPLINK_PASSWORD` | SMS, OTP |
| `APPLINK_CAAS_ENABLED=true` | the ৳10 charge. Without it the booking says "No booking charge" and there's no SMS to show |
| `LIVEKIT_*` | without it the whole *Talk to a doctor* feature is hidden |
| `OPENAI_API_KEY` | the chat scene |

**Rehearse each AppLink flow once off-camera** (reset by SMS, one booking, one notice). If AppLink
hasn't switched the app to live yet, you'll find out here rather than mid-take.

### 2. Put your Banglalink number on the demo parent

Use a real **019/014** phone you hold. The seed gives `parent@demo.bd` no number, and there's no
screen to change it, so after reseeding:

```sh
docker compose -f deploy/droplet/compose.yml exec -T db \
  psql -U shohojatri shohojatri -c "update users set phone='+88019XXXXXXXX' where email='parent@demo.bd';"
```

Then, logged in as the parent: **Settings → Messages** → turn on *useful information* by SMS.
(The switch records consent properly, so don't set it in SQL.)

### 3. Use up the seeded ৳10 credit

The seed gives the parent one credit, and a credit means **no charge and no OTP**, which is
exactly what you *don't* want on camera. So at least 2 hours before recording, book a session
with Dr. Tanvir Ahmed. It uses the credit. The booking you make on camera then goes through
AppLink.

> **Each on-camera booking takes a real ৳10 from your balance**, and each SMS about ৳2. Get the
> booking right in one or two takes. Cancelling ≥ 6 h ahead turns the ৳10 into a credit, and the
> *next* booking then uses that credit instead of charging. Cancel the stage booking only after
> you've finished filming.

### 4. Set up the screen

- **Browser:** 1920×1080 window, zoom 110–125 %, bookmarks bar hidden, no other tabs. English
  via the language toggle.
- **Two windows** (the login cookie is shared): normal = parent, incognito = doctor/admin.
- **Demo mode:** open `/en/home?demo=1` in the parent window, so the games replay a recorded
  sample and no child is on camera.
- **Phone in the shot:** mirror it with [scrcpy](https://github.com/Genymobile/scrcpy)
  (Android, USB) and put it in the corner of the recording, so the SMS arriving is crisp and
  clearly real. Do-not-disturb off, other notifications silenced.
- **Recorder:** OBS, one scene per clip below. Record the voiceover separately, then cut.

---

## Shot list

Times are the finished cut. Long waits are sped up in the edit; the "Caption" column is the
on-screen text.

### 0:00–0:10 · Hook

| Screen | Voiceover |
|---|---|
| Logo on the brand gradient, then the parent home with Rafi's card. | "Parents in Bangladesh can wait months to find out whether their child's development needs a closer look. Shohojatri lets them start today, from a phone." |

Caption: **Shohojatri · সহযাত্রী — from first worry to long-term support**

### 0:10–0:35 · Screening (parent window)

| Do | Voiceover |
|---|---|
| Tap Rafi's card → it resumes at the activities. Flash the **Send short videos to the doctor?** screen for a second (leave it unticked). | "A parent answers twenty simple questions, then plays short games with their child." |
| **Play the demo games** → the eye check and games replay. **Speed up 4–6×.** | "The camera is turned into measurements on the phone: where the child looked, how quickly they turned to their name. Video leaves the phone only if the parent says yes." |
| Tick *a panel doctor may review this screening* → **Send to a doctor** → *Waiting for the doctor*. | "And the parent sees no score. It's simply pending, until a doctor signs." |

Caption during the games: **Demo: a recorded sample, no child on camera**

### 0:35–0:55 · The doctor signs (incognito, `doctor@demo.bd`)

| Do | Voiceover |
|---|---|
| **Reviews** → claim the one waiting **0 days** → measurements beside the **AI draft** (High). | "A doctor on our panel claims it and sees the measurements next to the AI's draft." |
| Change *Level of concern* to **Elevated**, pick a template, edit one sentence. | "The draft is only a suggestion. Here the doctor disagrees, and writes the findings in their own words…" |
| **Review and sign** → tick → **Sign and send to the parent**. Hold on the name and registration number. | "…then signs with their name and registration number." |

Don't rehearse signing on the recording data: it can't be undone without a reseed.

### 0:55–1:08 · The report (parent window)

| Do | Voiceover |
|---|---|
| Reload → the notification → **Rafi's result**: the doctor's level, *What the doctor saw*, *What went well*, the signature. | "The parent reads the doctor's words, strengths beside concerns, with a named clinician behind every result." |
| **Share the report with a doctor** → **Make a link**. | "One tap shares it with a school or a GP, on a link that expires." |

### 1:08–1:23 · The AI that knows the child (parent window)

| Do | Voiceover |
|---|---|
| Rafi → **Timeline**, quick scroll past parent, teacher and doctor entries. | "After a diagnosis, the same record keeps growing. Parents, teachers and therapists log to one timeline." |
| **Chat** → tap **Make a status report for Rafi** → let it stream. Hold on a citation. | "The assistant answers only from that record, shows where each answer came from, and drafts a status report before the next appointment." |

If the stream is slow, cut it at the edit; don't speed up text people should read.

### 1:23–1:50 · AppLink, live (parent window + phone)

This is the scene the video is judged on. Keep the phone visible the whole time.

| Do | Voiceover |
|---|---|
| Home → **Talk to a doctor** → Dr. Tanvir Ahmed → pick a time → *About* → the consent screen (fee, "not recorded", the ৳10) → **Pay**. | "Need to talk it through? The parent books a short call with a registered doctor." |
| The phone buzzes: **the OTP SMS arrives**. Zoom the phone in the edit. | "The ৳10 booking charge comes straight from their Banglalink balance, through AppLink. No card, no wallet. Just a code by SMS." |
| Type the code → *Waiting for Banglalink to confirm the ৳10…* → **Booked**. | "Confirmed — and the ৳10 counts toward the doctor's fee." |
| *(Cut to admin, incognito, `admin@demo.bd`)* **Messages** → **Write a notice**: "Free screening camp in Sylhet on Friday" → **Also send as SMS** → **Check who gets it** → **Send it**. The phone buzzes again. | "And when a free screening camp comes to a district, one notice reaches every parent who asked for it, by SMS, even without mobile data." |

Captions: **Paid from mobile balance · Banglalink AppLink CaaS** · **SMS via Banglalink AppLink**

The confirmation can take a few seconds; cut the wait, not the moment it turns to *Booked*.

### 1:50–2:00 · Close

| Screen | Voiceover |
|---|---|
| Flip the language toggle to **বাংলা** on Rafi's profile, then the logo end card. | "From first worry to long-term support. One child, one record, in Bangla, on any phone. Shohojatri." |

End card: logo, the web address, **"Screening is reviewed and signed by a doctor. The app does not diagnose."**

---

## If AppLink CaaS isn't live yet

Swap the booking for **password reset by SMS** (it uses AppLink's OTP alone, no charge flow):
log out → **Forgot password** → your 019/014 number → the code arrives on the phone → enter it →
new password. Voiceover: *"Forgot your password? A code arrives by SMS through Banglalink
AppLink, and nobody needs an email address."* Keep the campaign SMS beat as it is.

## Editing notes

- **Three lines must land:** video leaves the phone only with the parent's yes; the parent never
  sees a score; a named doctor signs every result. Never say the app diagnoses.
- Speed ramps on every wait (games, signing, the charge confirmation). Never sit in silence.
- Quiet music bed, ducked under the voice. Captions on: many people watch muted.
- Cursor highlight on; clicks visible. Crop the browser chrome if it looks busy.
- Export 1080p MP4 and check the length is **under 2:00**, not at it.
