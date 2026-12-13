# Bangla strings to review

Strings a native speaker should check for natural, simple spoken register (CLAUDE.md §6). Remove an entry once reviewed.

- // TODO(bn-review) `errors.conflict` — "এটি অন্য কোনো পরিবর্তনের সাথে মিলছে না। পাতাটি আবার খুলে দেখুন।"
- // TODO(bn-review) `errors.validation_error` — "দাগ দেওয়া ঘরগুলো" for "the marked fields"
- // TODO(bn-review) `errors.method_not_allowed` — "এই কাজটি এখানে করা যায় না।"
- // TODO(bn-review) `auth.signup.contactVia` — "যা দিয়ে লগ ইন করবেন" (label of the phone/email tabs)
- // TODO(bn-review) `auth.setPassword.ruleMet` / `ruleNotMet` — "(হয়েছে)" / "(এখনো হয়নি)" (screen-reader only)
- // TODO(bn-review) `auth.login.forgotHelp` — shown only when SMS codes aren't configured; wording of "contact the team"
- // TODO(bn-review) `homes.specialist.next` — "আপনার দেখা শিশুদের" for "the children you see" (avoids "রোগী")
- // TODO(bn-review) `admin.create.specialtyPlaceholder` — "শিশু স্নায়ুবিকাশ" for "child neurodevelopment"
- // TODO(bn-review) `admin.create.registrationHint` — "সংশ্লিষ্ট পেশাজীবী সংস্থা" for "relevant professional body"
- // TODO(bn-review) `errors.account_inactive` — "অ্যাকাউন্টটি এখন বন্ধ আছে" for "deactivated"
- // TODO(bn-review) `children.status.companion` — "সহযাত্রী প্রোফাইল" for the post-diagnosis profile
- // TODO(bn-review) `children.scope.education` / `clinical` — "শিক্ষা" / "চিকিৎসা" as access-scope chips
- // TODO(bn-review) `access.requestTitle` — "শিশুর প্রোফাইল দেখার অনুরোধ" for "Request access to a child"
- // TODO(bn-review) `activity.update` — word order "{actor} বদলেছেন {subject} কী দেখতে পাবেন"
- // TODO(bn-review) `activity.approve` — "{subject}-এর অনুরোধে অনুমোদন দিয়েছেন"; the `-এর` suffix after Latin names (e.g. "Rafi-এর") throughout
- // TODO(bn-review) `activity.resources.diagnosis` — "ডায়াগনোসিসের তথ্য" (loanword chosen over "রোগনির্ণয়")
- // TODO(bn-review) `notifications.markAll` — "সব পড়া হয়েছে" as a button label

### B4 — screening questionnaire

- // TODO(bn-review) **All 20 questionnaire items** (`apps/api/app/seed/questionnaire.yaml`, `text_bn`): SCREENING_SPEC §3.2 requires review by a native-speaking clinician before any pilot. The items avoid the child's name and use "শিশু"; check that this reads naturally.
- // TODO(bn-review) `screening.options.communication.*` and `screening.optionHints.communication.*` — q13 answer cards ("কয়েকটা শব্দ জুড়ে বলে", "আওয়াজ বা ইশারায় বোঝায়" …), written for this phase, not in the spec
- // TODO(bn-review) `screening.options.hearing.*` — "হ্যাঁ, সব ঠিক পাওয়া গেছে" / "হ্যাঁ, সমস্যা পাওয়া গেছে" / "না, করা হয়নি"
- // TODO(bn-review) `screening.domains.*` — short domain labels in the question header, e.g. "একসাথে দেখা" (joint attention), "আপনার মুখ দেখে বোঝা" (social referencing), "আগের শব্দ ও দক্ষতা" (regression, chosen to avoid an alarming word)
- // TODO(bn-review) `screening.consent.points.onDevice.body` — "মাপজোখ" for "measurements"
- // TODO(bn-review) `screening.details.informants.other_caregiver` — "অন্য কেউ যিনি দেখাশোনা করেন" (long for a chip; the design used "অন্য কেউ")
- // TODO(bn-review) `screening.question.aiTitle` — "সহযাত্রী বুঝে নিয়েছে" (from the design) over a literal "AI read your answer"
- // TODO(bn-review) `screening.later` — "পরে করব" for "Continue later"

### B7 — results, reports, sharing, demo mode

- // TODO(bn-review) `results.classes.*` — badge labels "কম / মাঝারি / বাড়তি / উচ্চ" without "ঝুঁকি" (the design's "কম ঝুঁকি" … reads as a chance of autism, CLAUDE.md §2 rule 2); check they're clear next to the gauge
- // TODO(bn-review) `results.gaugeLabel` — "প্রাথমিক লক্ষণের স্কোর" for "early-signs score"; `report.clinician.score` — "বিকাশ-সংক্রান্ত উদ্বেগের স্কোর" for the doctor's "developmental concern score"
- // TODO(bn-review) `results.scoreNote` — "… অটিজম হওয়ার সম্ভাবনা নয়" (needs a clinician's eye: it names autism to say what the score is not)
- // TODO(bn-review) `results.meaning.*` and `results.support` — adapted from the design's Results R1–R4 copy; `meaning.moderate|elevated|high` use "{name}-এর" after Latin names
- // TODO(bn-review) `findings.items.*` — 19 short paraphrases of the questionnaire items (concern and strength forms), e.g. "নাম ধরে ডাকলে {মাঝে মাঝে / খুব কম} সাড়া দেয়"; C items use "প্রায়ই / মাঝে মাঝে"
- // TODO(bn-review) `findings.free_play.repetitive_movement` — "শরীরের ওপরের অংশের একই নড়াচড়া" for "repeated upper-body movement" (must not sound like a diagnostic label)
- // TODO(bn-review) `findings.joint_attention.followed` — "আঙুল দিয়ে দেখানো খেলনার দিকে … তাকিয়েছে" covers both the on-screen character and the parent pointing
- // TODO(bn-review) `recommendations.*` — §6.2/§6.3 recommendations in Bangla (not in the spec), e.g. "বিকাশ মূল্যায়ন" for "developmental assessment"
- // TODO(bn-review) `results.confidence.levels.*` — "ভালো / মাঝারি / কম" for Good / Fair / Limited
- // TODO(bn-review) `report.clinician.*` — the whole Bangla doctor report (table headers, metrics lines, method and limits), e.g. "গ্রহণযোগ্য চেষ্টা" for "valid trials", "ক্যালিব্রেশন", "ন্যূনতম শ্রেণি" for "floors"; a clinician should read it
- // TODO(bn-review) `share.*` — share sheet copy (from design S1–S3 where it exists): "নিজে থেকেই বন্ধ হবে", "লিংকটি এখনই বন্ধ করুন", the "shown only once" note
- // TODO(bn-review) `demo.profiles.*` and `settings.demo.*` — "ডেমো মোড", "রেকর্ড করা নমুনা" for "recorded sample session"

### B6 — camera games

- // TODO(bn-review) `activities.nameCall.callNow` — "এখন একবার নাম ধরে ডাকুন" (from the design) and `watchingHow` "আর ডাকবেন না, চুপচাপ থাকুন"
- // TODO(bn-review) `activities.point.*` — the live-pointing steps: "খেলনাটা যেন ছবির বাঁ দিকে দেখা যায়, তারপর বাঁ দিকে চাপুন" (long for the camera overlay; check it reads at a glance)
- // TODO(bn-review) `activities.copy.moves.*` — "হাত উপরে", "হাততালি", "হাত নাড়া", "মাথা ছোঁয়া"; the voice lines "এভাবে করো!" / "এত্ত বড়!" come from the spec
- // TODO(bn-review) `activities.outcome.*` — "কম পরিষ্কার" for a `low` task and "মাপা যায়নি" for an inconclusive one; check they don't sound like a judgement of the child
- // TODO(bn-review) `activities.camera.promise.*` and `screening.activities.privacy` — the on-device promise: "ছবি ও শব্দ কখনো এই ডিভাইস ছেড়ে যায় না — শুধু সংখ্যা (মাপজোখ) পাঠানো হয়". Check that "মাপজোখ" reads as *measurements* and not as *marks out of ten*.
- // TODO(bn-review) `activities.setup.device.*` — "ফোন (হাতে ধরব)" / "ল্যাপটপ বা ট্যাবলেট (টেবিলে রাখব)"
- // TODO(bn-review) `{name}-কে` / `{name}-এর` after Latin names throughout `activities.*`

### Deploy — demo banner, offline page, install prompt

- // TODO(bn-review) `demoBanner.dismiss` — "বার্তাটি বন্ধ করুন" (screen-reader label of the ✕)
- // TODO(bn-review) `pwa.install.title` — "ফোনে অ্যাপ হিসেবে রাখুন" for "Add Shohojatri to your phone"
- // TODO(bn-review) `pwa.install.iosSteps` — keeps Safari's menu item “Add to Home Screen” in English (iOS has no Bangla UI); check the description of the Share icon
- // TODO(bn-review) `meta.pages.offline` / `offline.title` — "ইন্টারনেট নেই" / "ইন্টারনেট সংযোগ নেই"

### B8 — results chat

- // TODO(bn-review) `resultsChat.banner` — "আমি রিপোর্টটা বুঝতে সাহায্য করি — এটি রোগনির্ণয় নয়।" (from the design's C1 frame, lightly edited)
- // TODO(bn-review) `resultsChat.intro` — "আমি শুধু এই স্ক্রিনিংয়ের তথ্য দেখে উত্তর দিই"
- // TODO(bn-review) `errors.ai_unavailable` — "আপনার প্রশ্নটা বক্সেই আছে" for "your question is still in the box"
- // TODO(bn-review) The model's Bangla replies: `results_explainer.md` asks for simple spoken Bangla and "আপনার সন্তান/বাচ্চা"; check real replies with a native speaker before a pilot.

### B9 — companion profile, characteristics, timeline

- // TODO(bn-review) `companion.diagnosis.kinds.*` — "অটিজম, সাথে অন্য একটি অবস্থা", "অন্য কোনো বিকাশজনিত অবস্থা" for "another developmental condition"
- // TODO(bn-review) the characteristics questionnaire (`apps/api/app/seed/characteristics.yaml`, every `text_bn` and `bn`) — e.g. "নিজের কথা বোঝায়", "বড়দের হাত ধরে টেনে নিয়ে যায়", "এড়িয়ে চলে / খোঁজে / পার্থক্য নেই" for the sensory grid; a clinician should read it
- // TODO(bn-review) `logs.domains.*` — "ভাষা ও যোগাযোগ", "আচরণ ও আবেগ", "দৈনন্দিন কাজ" for daily living, "চলাফেরা" for motor
- // TODO(bn-review) `logs.types.*` — "যা দেখলাম" for observation, "দুশ্চিন্তা" for concern, "ক্লিনিক্যাল নোট" (kept as a loanword)
- // TODO(bn-review) `logs.moods.*` and `logs.faces.*` — "মন খারাপ / অস্থির / শান্ত / খুশি / খুব খুশি"
- // TODO(bn-review) `logs.templates.*` — the teacher and specialist template headings ("যা কাজে দিয়েছে", "বাসার জন্য পরামর্শ")
- // TODO(bn-review) `logs.visibility.*` — "শুধু বিশেষজ্ঞ" for clinical, "ব্যক্তিগত" for private
- // TODO(bn-review) `logs.explain.*` — "সহজ করে বুঝিয়ে দিন" (from the design), "আমার নোট হিসেবে রাখুন"; and the model's Bangla explanations (`log_explainer.md`) need a native speaker's check with a real key
- // TODO(bn-review) `notifications.kinds.log_added` / `log_digest` — "{child}-এর বিষয়ে" after Latin names

### Companion chat (first version)

- // TODO(bn-review) `companionChat.empty.*` — "{name}-এর বিষয়ে যা খুশি জিজ্ঞেস করুন", "আমি শুধু {name}-এর লগ আর নোট দেখে উত্তর দিই। আমি ডাক্তার নই, রোগনির্ণয়ও করি না।"
- // TODO(bn-review) `companionChat.source.*` — "শিক্ষকের নোট" (gender-neutral; the design has "শিক্ষিকার"), "অভিভাবকের লগ", "বিশেষজ্ঞের নোট"
- // TODO(bn-review) `companionChat.urgent.*` — the urgent card ("এখনই একজন ডাক্তারের সাথে কথা বলুন", "এটা চ্যাটে সামলানোর বিষয় নয়"); a clinician should read it with OPEN_QUESTIONS #20
- // TODO(bn-review) `companionChat.suggestions.*` — e.g. "“{goal}” — এই লক্ষ্যে {name} কেমন এগোচ্ছে?", "{name} অস্থির হলে কী করলে শান্ত হয়?"
- // TODO(bn-review) `companionChat.errors.*` — "আজকের প্রশ্নের সীমা শেষ", "সমস্যাটা আমাদের দিকে"
- // TODO(bn-review) the model's Bangla replies (`companion_system.md`) need a native speaker's check with a real key (`scripts/try_chat.py`)

### SMS — password reset and campaign messages

Written without a native reviewer; the whole block needs checking for natural spoken register.

- // TODO(bn-review) **All of `auth.forgot.*`** — the reset-by-SMS flow. Especially:
  - `chargeNote` — "এই এসএমএসের জন্য আপনার অপারেটর প্রায় ২ টাকা কাটতে পারে।" This sentence is the
    one a parent must understand before they are charged, so it matters most.
  - `operatorNote` — naming Banglalink as "০১৯ বা ০১৪"; is quoting the prefixes clearer than the
    operator name for a parent in a district town?
  - `codeSubtitle` — the masked number reads "{phone} নম্বরে"; check the postposition.
  - `expiresIn` / `resendIn` — a countdown mid-sentence in Bangla digits.
- // TODO(bn-review) **All of `settings.messages.*`** — the two consent switches. Especially:
  - `promotional` / `promotionalHelp` — "অফার ও প্রচার"; is "প্রচার" the right word, or does it
    read as political campaigning?
  - `stopNote` — keeps `21213` and `STOP` in Latin on purpose (they are typed into the phone's
    own SMS app, not into ours), but mentions `বন্ধ` as the Bangla keyword. Check it reads well
    mixed.
  - `districtHint` — explains that leaving the district empty still gets nationwide notices.
- // TODO(bn-review) **All of `admin.campaigns.*`** — admin-facing, so lower priority, but
  `chargeWarning` and `segmentsWarning` are the two that guard against spending a parent's money.
- // TODO(bn-review) **All 64 `districts.*` and 8 `divisions.*` names** — standard spellings, but
  worth one pass: `চাঁপাইনবাবগঞ্জ`, `ঝালকাঠি`, `কক্সবাজার`, `নেত্রকোণা`, `মৌলভীবাজার`,
  `ব্রাহ্মণবাড়িয়া` are the ones most often written differently.
- // TODO(bn-review) `errors.otp_*`, `errors.sms_*`, `errors.campaign_*` — one line per failure
  state, each needs to say what the reader should do next.

## Panel review (R1-R8)

The whole `review.*` namespace is written for a Bangladeshi clinician, not a parent, and none of
it has been read by one yet.

- // TODO(bn-review) **`review.templates.*` — every one of the twelve clinical narrative
  templates needs a native-Bangla clinician's review, not a translator's.** They are what a busy
  doctor will send to a worried parent, often with light editing, so register, hedging and
  warmth all matter more here than anywhere else in the app. Specifically: whether "বিকাশগত
  উদ্বেগের মাত্রা" is the phrase a Bangladeshi developmental specialist would actually use;
  whether "মূল্যায়ন" alone reads as a formal developmental assessment; and whether the closing
  "এটি রোগনির্ণয় নয়" lands as reassurance rather than as a disclaimer.
- // TODO(bn-review) `review.verdict.*` — the field labels a doctor writes into, especially
  "উদ্বেগের মাত্রা" for "level of concern" and "ক্লিনিক্যাল নোট" (loanword kept deliberately).
- // TODO(bn-review) `signature.title` — "দেখে সই করেছেন" for "reviewed and signed by". It must
  claim exactly what it is (a named doctor took responsibility) and no more: not "যাচাই করা"
  ("verified"), which would imply something checkable.
- // TODO(bn-review) `pending.*` — "ডাক্তারের অপেক্ষায়" and `pending.noSla`. A parent waiting for
  a result is the most anxious reader in the app; the wording must be honest without alarming.
- // TODO(bn-review) `screening.consent.points.*` — the four points of `screening-consent-4`.
  This is the app's central promise, and `onDevice` is the sentence that has to be unambiguous:
  picture and sound leave the phone **only** if the parent says yes to videos before the games.
  "ভিডিও পাঠাবেন কি না, আপনিই ঠিক করবেন" must not read as "videos are sent unless you stop it".
- // TODO(bn-review) `screening.submit.consentBody` — the sentence a parent reads before agreeing
  that a panel doctor may read their child's measurements and the app's draft. Also
  `consentBodyVideo`, its twin for a parent who sent videos.

## Videos for the doctor (2026-11-30)

- // TODO(bn-review) `screening.video.*` — the optional video question (`video-consent-1`). It
  is a consent text: who sees the videos, how long they are kept, the data they use. The tick
  must read as an opt-in ("হ্যাঁ, … পাঠান"), and "চাইলে তবেই" as "only if you want", not as a
  nudge. Check "এমবি" for MB is what a parent would recognise on their data balance.
- // TODO(bn-review) `screening.submit.videos.*` — upload progress; "পেজটি খোলা রাখুন" in
  particular.
- // TODO(bn-review) `review.clips.*` — clinician-facing. "ইঙ্গিত" for the joint-attention "cue"
  and "ডাক" for a name call are guesses.
- // TODO(bn-review) `errors.clinician_report_restricted` — error text a parent may hit
  mid-screening.
- // TODO(bn-review) `admin.panel.*` — admin-facing, so register matters least, but
  "প্যানেলে যোগ করুন" should still be checked.
- // TODO(bn-review) `report.referral.*` — the sheet a parent hands to a doctor. It is read by
  both, which is the hard part.

## Counselling sessions (2026-12-07)

- // TODO(bn-review) `counselling.booking.forChild`, `briefShared`, `briefNotShared` — added
  after the browser walkthrough so the parent's session page says which child it's about and
  whether the record summary went to the doctor. Also `calls.notYet`, which now carries the
  day ("কল খুলবে বুধ ৯ ডিসে, ৬:৫০ PM-এ।"); `bn-BD` prints AM/PM in Latin letters, as it does
  across the app.
- // TODO(bn-review) `counselling.consent.*` and `counselling.book.price*`, `cancelRules` — the
  consent a parent agrees to before the ৳10 OTP (COUNSELLING_SPEC §8). The money must be
  unmistakable: ৳10 now, the rest paid to the doctor directly, and when the ৳10 comes back.
  "পথে এনক্রিপ্ট করা থাকে" for "encrypted in transit" is a guess a parent may not follow.
- // TODO(bn-review) `counselling.book.shareBrief*` — what the counsellor sees if the parent
  says yes. "সারাংশ" for "summary/brief" and "রোগনির্ণয়" for "diagnosis" should be checked.
- // TODO(bn-review) `counselling.states.*`, `counselling.credit.*` — short status words;
  "অভিভাবক যোগ দেননি" for a no-show must not read as blame.
- // TODO(bn-review) `calls.*` — the call screen, read on a phone with a weak signal. "দাগটা
  নড়া উচিত" for the mic level bar, and "MB" left in Latin letters on purpose (it's what a
  data balance shows).
- // TODO(bn-review) `counselling.note.*`, `counselling.settings.*` — doctor-facing; register
  matters less, but "ছুটি" for "time off" may read as only a holiday.
- // TODO(bn-review) `notifications.kinds.counselling_*` — the cancellation one uses an ICU
  `select` on who cancelled; both branches need checking.
- // TODO(bn-review) `screening.video.readConsentFirst`, `readConsent`, `screening.consent.updated`
  — shown on a screening begun under the old consent, sending the parent back to read the new
  one before videos. It must not sound like they did something wrong.
- // TODO(bn-review) `screening.activities.privacyNoVideo` — video offered but not chosen.
- // TODO(bn-review) The password-reset SMS (`_SMS` in `apps/api/app/core/password_reset.py`,
  not in this folder because the API sends it): "সহযাত্রী পাসওয়ার্ড কোড {code}। ৫ মিনিট কাজ করবে।
  কাউকে বলবেন না।" Must stay within 70 characters (one SMS); a test checks.
- // TODO(bn-review) `settings.messages.connect.*`, `auth.forgot.chargeNote`,
  `errors.sms_already_subscribed` — connecting a number to Shohojatri's SMS service, which
  Banglalink bills at ১.৩৯ টাকা a day. The charge must read plainly, and "যুক্ত করুন" for
  "connect" should be checked.
- // TODO(bn-review) `counselling.book.priceCharge`, `payAndBook`, `otpBody`,
  `settings.messages.connect.body` — the ৳১০ booking charge now names Banglalink's total with
  VAT and tax, ৳১৩.৯০ (seen on the operator's SMS, 2026-12-13). Check "ভ্যাট ও করসহ" reads
  naturally.
