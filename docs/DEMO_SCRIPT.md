# Demo script — 5 minutes, no sign-up

One child, one continuous record: **screening → a doctor signs → the doctor opens the child's
profile → back to the parent → long-term support → ask the AI.** Every account already exists
(password `demo1234` for all), so nobody signs up.

## Before you go on (2 minutes, not part of the 5)

**Reset the data** (stop the API first; this wipes the local SQLite file):

```powershell
cd apps/api
Remove-Item shohojatri.db
.venv\Scripts\alembic.exe upgrade head
.venv\Scripts\python.exe -m app.seed
.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
```

**Two windows**, because the login cookie is shared per browser:

| Window | Used for | Signed in as |
|---|---|---|
| A — normal | the parent | `parent@demo.bd` |
| B — incognito | the doctor, then the public share link | `doctor@demo.bd` |

**Checklist**

- [ ] Window A: open `/en/home?demo=1`. This turns on demo mode for this browser, so the activities replay recorded sessions and no camera is needed. Use the language toggle for English. (Bangla is the default; switch back to `বাংলা` for a Bangla-speaking audience.)
- [ ] Window A: log in as the parent. Rafi's card shows a screening to **continue**.
- [ ] Window B: log in as the doctor, then leave it on the **Reviews** queue.
- [ ] The queue shows two screenings. **Claim the one waiting 0 days** (yours). The one waiting 2 days is the seeded one.
- [ ] Do not rehearse the sign step on the real data. It cannot be undone without a reseed.
- [ ] Optional, for the last scene: your AI key must be set (`OPENAI_API_KEY`) and you need a network connection.

---

## Run of show

### 0:00–0:30 · The problem, then the parent (window A)

**Say:** "A parent worried about their child's development usually waits months to be seen. Shohojatri lets them start today, from a phone, in Bangla. The app gathers evidence. It never decides. A real doctor does."

**Do:** Point at Rafi's card on the parent home.

### 0:30–1:45 · Screening (window A)

**Do**

1. Tap Rafi's card to continue the screening. It resumes at the activities. *(The 20 questions are already answered. Say so rather than hide it.)*
2. Tap **Play the demo games**. Eye check and each game replay from a recorded sample, with a short "Looking at the games" screen.
3. On **Send it to a doctor**, tick *Yes, a panel doctor may review this screening* and tap **Send to a doctor**.
4. The *Waiting for the doctor* screen appears.

**Say**

- While the games run: "In real use the parent plays short games with their child. The camera and microphone are processed on the phone into numbers like where the child looked and how fast they turned. **No video or audio is recorded or uploaded.** Tonight we're replaying a sample so I don't need a child on stage."
- On the waiting screen: "The parent sees **no score**, and the app says nothing about a result. Until a doctor signs, it's simply *Pending*."

### 1:45–3:00 · The doctor signs (window B)

**Do**

1. **Reviews** → claim the screening waiting **0 days** → **Claim and review**.
2. Show the measurements beside the **AI draft**. Point out the draft level (it will read **High**).
3. Under *Level of concern* choose **Elevated** (a deliberate override). Pick a starter template, edit a sentence in your own words, tick one ready-made next step.
4. **Review and sign** → read the sheet *"This is exactly what the parent will see"* → tick the confirmation → **Sign and send to the parent**.

**Say**

- "The doctor sees the numbers and the AI's **draft** side by side. The draft is a suggestion. Here the doctor disagrees with it, and the doctor's word is what counts."
- "Until they claimed this, they couldn't even see the child's name. And they can't see anything else about the family."
- On the sign sheet: "Their name, registration number and organisation are stamped on the report. A named clinician is behind every result a parent sees."

> If asked "is this a diagnosis?": the **app** never diagnoses. The result is the doctor's own signed assessment, in their words. A formal diagnosis still comes from a direct clinical assessment, which the report recommends.

### 3:00–3:40 · The child's profile and a note (window B)

**Do**

1. **My children** → **Rafi** → his profile (diagnosis, strengths, sensory needs, goals).
2. Add a **Clinical note** (*logs → New*). Suggested text: *"Reviewed follow-up screening. Recommend hearing check before the next speech session. Good engagement with number games."* → **Save**.

**Say:** "This is the second, separate permission. The parent approved this doctor on Rafi's care team, which they can revoke any time, and every look is audit-logged. The reviewer role from a minute ago could never open this."

### 3:40–4:15 · Back to the parent: the report and the link (window A)

**Do**

1. Reload. The notification says the result is ready. Open **Rafi's result**.
2. Show the doctor's confirmed level, **"What the doctor saw"**, **"What went well"** and the signature block.
3. Tap **Share the report with a doctor** → **Make a link** → **Copy**.
4. Paste the link into **window B** (incognito, so it is logged out). The read-only report opens with no login. The link also shows an expiry date.

**Say:** "Notice there's no number anywhere. 'Shohojatri does not give your child a number.' The parent reads the doctor's words, and strengths sit beside concerns. This link goes to a GP or a school. It expires, and the parent can close it any time."

### 4:15–4:40 · After diagnosis: the care record (window A)

**Do**

1. Go back to **Rafi** → **Timeline**. Scroll: three months of entries from his mother, his teacher and the doctor, including **the clinical note you wrote 90 seconds ago**.
2. Optionally show **Care team** (Nasrin the teacher approved; a second teacher waiting for approval).

**Say:** "Same child, same record. Now parent, teacher and specialist all log into one timeline, each seeing only what the parent allows."

### 4:40–5:00 · The AI that knows the child (window A)

**Do:** Rafi → **Chat** (*Shohojatri AI*). Tap a suggestion such as **"What has improved for Rafi this week?"** or **"Make a status report for Rafi."** Let it stream.

**Say:** "It answers only from Rafi's record and cites it. It never changes medication and it sends anything urgent to a professional. Ask it for a status report before the next appointment and it's ready."

**Close:** "Screening to signed result to long-term support, one record, in Bangla. That's Shohojatri."

---

## Optional: 2 minutes of counselling (parent's phone + doctor's laptop)

Only on a deploy with `LIVEKIT_*` set (docs/DEPLOY.md, "Counselling calls"); otherwise the
feature is hidden and this segment doesn't exist. A call can only be joined from 10 minutes
before its start, and a session can only be booked 2 hours ahead, so **book the stage session
beforehand**.

**Before the pitch (at least 2 hours ahead):** on the parent's phone, **Talk to a doctor** → Dr.
Tanvir Ahmed → pick the slot closest to your segment → About: "স্কুলের রুটিন" → leave **Share a
summary** on → **Agree and book**. It is paid by the seeded ৳10 credit, so there is no OTP.
Check it says **Booked**. Use a phone for the parent and the laptop for the doctor: two
microphones in one room will howl, so keep the phone's volume low or use earphones.

| Time | Window | Do | Say |
|---|---|---|---|
| 0:00 | Parent phone | Home → **Talk to a doctor**. Show the doctor's card: fee, registration number, next free times. Open a doctor's booking and go as far as **Before you book**. Don't book. | "A parent books a short call with a registered doctor. Everything they agree to — who the doctor is, that the call isn't recorded, the ৳10 and when it comes back — is on this screen before any code is sent." |
| 0:30 | Parent phone | Back → the session you booked → **Join the call** → **Test my microphone** → **Join the call**. | "Voice first, camera off — it's built for mobile data, and it tells you what the call will cost." |
| 0:50 | Doctor laptop | **Sessions** → the same session → **Read Rafi's summary** (show the signed screening in it) → **Join the call**. Say hello; turn the parent's camera on for a moment. | "The doctor sees only what the parent chose to share, and the parent sees every time it's opened." |
| 1:20 | Doctor laptop | **End**. Write two lines in **Your session note** → **Save note**. | "The doctor writes in their own words. No AI touches the note." |
| 1:40 | Parent phone | Open the session → the note → **Add to Rafi's timeline** (Care team). | "And it's not in Rafi's record until the parent puts it there — then the care team and the assistant can use it." |

The seed also has a completed session three weeks ago whose note is already in Rafi's timeline,
if you'd rather show the result than make it live.

## If something goes wrong

| Symptom | Fix |
|---|---|
| "Play the demo games" button isn't there | Demo mode is off. Open any parent page with `?demo=1` and reload. |
| You claimed the wrong queue item | **Release it back to the queue**, then claim the one waiting 0 days. |
| Parent still shows *Pending* after you signed | Reload the page. |
| AI chat says it isn't available | No key, no network or the daily cap is used up. Show the suggestion chips and the status-report option instead, and skip to the close. |
| No "Talk to a doctor" card | `LIVEKIT_*` isn't set on the API. Skip the counselling segment. |
| The session says "You can join from …" | It's more than 10 minutes before the start. Talk through the pre-join screen from the consent instead. |
| The call shows "Waiting for … to join" for long | Check both devices are on the same session and the doctor's tab allowed the microphone. |
| Anything is off or you want to rerun | Reseed with the commands at the top (~30 seconds). |

## What's in the seed that this script relies on

| Item | Detail |
|---|---|
| Rafi (`SJ-7K3QX`, 38 months) | Signed Elevated screening 4 months ago; diagnosis, characteristics, 3 months of logs, medicine, therapy schedule, reminders |
| Screening #4 | Follow-up, questionnaire done, activities not started. **This is your live screening.** |
| Screening #3 | Seeded, already in the doctor's queue, waiting 2 days. Ignore it on stage. |
| Nuha | Second child with a signed Low screening, for the "no concern" path if asked |
| Ayaan (`SJ-2P9WH`, 26 months) | Third child with a signed High screening and no diagnosis yet, for the "high concern" path if asked |
| Accounts | `parent@demo.bd`, `doctor@demo.bd` (on the review panel, the counselling panel and Rafi's care team), `teacher@demo.bd`, `teacher2@demo.bd` (pending), `admin@demo.bd` |
| Counselling (only with `LIVEKIT_*`) | A completed session for Rafi with its note in his timeline, an upcoming one (2+ days away), and one available ৳10 credit for the stage booking |

---

## Presenter's notes

- **Keep it moving.** Narrate over the loading screens (the demo games, the signing). Never wait in silence.
- **Say it up front:** the 20 questions are already answered, and the games are a replay, so you don't need a child on stage.
- **Three lines to land:** no video or audio leaves the device; the parent never sees a score; a named doctor signs every result.
- **Don't say "diagnosis" for the app.** The app drafts. The doctor's signed assessment is theirs.
- **Claim the right queue item:** the one waiting 0 days.
- **Short on time?** Cut the care-team view and the profile tour, never the doctor signing or the chat.
- **Sample data:** doctors, schools and numbers are fictional and labelled "Sample". Say so if asked.
- **Reset:** rerun the reseed commands at the top (about 30 seconds) before every run.
