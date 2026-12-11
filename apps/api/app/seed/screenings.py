"""Demo screenings, reviews and signatures (CLAUDE.md §10, SCREENING_SPEC §9).

Four of them, each doing a job in a pitch:

1. **Rafi, reviewed and signed** four months ago — Elevated, confirmed by the demo doctor, whose
   name the report carries.
2. **Nuha, approved and signed** — Low, the "no concern" path.
3. **A second screening for Rafi, waiting in the queue** — so a doctor logging in at a pitch has
   something to claim, and the parent has a Pending screen to show.
4. **A follow-up for Rafi, questionnaire done, activities not started** — the live screening
   in the 5-minute script (docs/DEMO_SCRIPT.md).
5. **Ayaan, approved and signed** — High, the "high concern" path: what a parent sees when the
   doctor asks for an assessment as soon as possible.

"""

import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.questionnaire import load_questionnaire
from app.core.screening_results import (
    CALIBRATION,
    Recording,
    calibrate,
    detect,
    score_screening,
    stored_calibration,
)
from app.core.screenings import CURRENT_CONSENT_VERSION
from app.models import (
    Child,
    Informant,
    Locale,
    ReviewDecision,
    Role,
    Screening,
    ScreeningAnswer,
    ScreeningReview,
    ScreeningStatus,
    ScreeningTask,
    User,
)
from app.models.base import utcnow
from app.scoring.config import load_config
from app.scoring.items import NOT_SURE, OTHER, Item
from app.scoring.names import RiskClass, TaskName
from app.seed.children import AYAAN_CODE, NUHA_CODE, RAFI_CODE
from app.seed.screening_fixtures import Profile, fixture

logger = logging.getLogger("app.seed")

FIXTURE_ORDER = (
    "calibration", "rtn", "joint_attention", "imitation", "gaze_preference", "free_play",
)  # fmt: skip

# The doctor's narrative, as a real reviewer would write it: specific and cautious. English, so
# a pitch audience who do not read Bangla can follow the signed report; a Bangla-speaking doctor
# writes in Bangla through the same field (narrative_locale).
RAFI_NARRATIVE = (
    "I reviewed Rafi's measurements. He turned toward his name on only one of six calls, and "
    "held eye contact only briefly when he did. In the pointing game he looked at the hand "
    "rather than where it pointed. He did not try to copy clapping or raising the hands. "
    "Repeated hand movements were seen several times during free play. On the positive side, "
    "he showed interest in the toys and stayed calm throughout. Taken together, my view is "
    "that the level of developmental concern is significant and he should have a direct "
    "assessment by a specialist."
)
NUHA_NARRATIVE = (
    "I reviewed Nuha's measurements. She turned quickly when her name was called and met the "
    "caller's eyes. In the pointing game she looked in the right direction, and she copied the "
    "clapping. Nothing worrying for her age stood out today, and the questionnaire answers "
    "raise no major concern either. Keep up everyday play and consider screening again in three "
    "to six months."
)

AYAAN_NARRATIVE = (
    "I reviewed Ayaan's measurements. He turned toward his name only once across the calls, "
    "and late. In the pointing game he followed the point once in six tries, and he copied one "
    "of the four actions. In the looking game he spent most of his time on the shapes side "
    "rather than the children. Hand-flapping and rocking were seen during free play. Your "
    "answers describe the same picture at home, including very few words for his age. Taken "
    "together, my view is that the level of developmental concern is high. Please arrange a "
    "developmental assessment with a specialist as soon as you can, with a hearing test as part "
    "of it. None of this is because of anything you did, and support that starts early helps "
    "most."
)

RAFI_STRENGTHS = "Interest in toys; calm and cooperative for the whole session."
NUHA_STRENGTHS = "Responds to her name, makes eye contact, and can imitate."
AYAAN_STRENGTHS = "Tried two of the actions; settled quickly and stayed with every game."


def seed_screenings(db: Session) -> int:
    """Creates the demo screenings once. Returns how many were created."""
    created = _seed_ayaan(db)
    rafi = _child(db, RAFI_CODE)
    nuha = _child(db, NUHA_CODE)
    if rafi is None or nuha is None:
        return created
    if db.scalar(select(Screening.id).where(Screening.child_id == rafi.id)) is not None:
        return created

    doctor = _user(db, "doctor@demo.bd")
    parent = _user(db, "parent@demo.bd")
    _enrol_on_panel(db, doctor)

    # 1. Rafi, four months ago: Elevated, reviewed and signed.
    rafi_screening = _screening(
        db,
        rafi,
        parent,
        age_months=34,
        when=utcnow() - timedelta(days=120),
        profile="elevated",
        worried=True,
    )
    _approve(
        db,
        rafi_screening,
        rafi,
        doctor,
        RiskClass.elevated,
        RAFI_NARRATIVE,
        RAFI_STRENGTHS,
        ["recommendations.class.elevated", "recommendations.hearing_test"],
        clinical_note=(
            "Low eye contact and absent response to name across trials; no imitation. "
            "Capture quality adequate. Agrees with the draft. Hearing review advised before "
            "attributing name-response failure to social communication."
        ),
        when=utcnow() - timedelta(days=118),
    )
    created += 1

    # 2. Nuha, a month ago: Low, the "no concern" path.
    nuha_screening = _screening(
        db,
        nuha,
        parent,
        age_months=19,
        when=utcnow() - timedelta(days=28),
        profile="typical",
        worried=False,
    )
    _approve(
        db,
        nuha_screening,
        nuha,
        doctor,
        RiskClass.low,
        NUHA_NARRATIVE,
        NUHA_STRENGTHS,
        ["recommendations.class.low"],
        clinical_note="Nothing of concern on video. Re-screen if the parent becomes worried.",
        when=utcnow() - timedelta(days=27),
    )
    created += 1

    # 3. Something in the queue, so a doctor logging in at a pitch has work to do.
    queued = _screening(
        db,
        rafi,
        parent,
        age_months=38,
        when=utcnow() - timedelta(days=2),
        profile="noisy",
        worried=True,
    )
    db.add(
        ScreeningReview(
            screening_id=queued.id,
            attempt=1,
            submitted_at=queued.submitted_at or utcnow(),
            ai_score=(queued.result_json or {}).get("score"),
            ai_class=(queued.result_json or {}).get("risk_class"),
            ai_scoring_version=queued.scoring_version,
        )
    )
    db.commit()
    created += 1

    # 4. A follow-up screening for Rafi with the 20 questions already answered. A live pitch
    # cannot afford 40 taps, so the parent resumes at the activities, replays the demo games and
    # submits: the part of the journey worth watching.
    _begin(db, rafi, parent, age_months=38, when=utcnow() - timedelta(hours=1), worried=True)
    db.commit()
    created += 1
    return created


def _seed_ayaan(db: Session) -> int:
    """5. Ayaan, ten days ago: High, reviewed and signed. Seeded on its own, like the child,
    so an older demo database gains it on the next run."""
    ayaan = _child(db, AYAAN_CODE)
    if ayaan is None:
        return 0
    if db.scalar(select(Screening.id).where(Screening.child_id == ayaan.id)) is not None:
        return 0
    doctor = _user(db, "doctor@demo.bd")
    _enrol_on_panel(db, doctor)
    # The `elevated` replay plus worried answers drafts High at this age (asserted in
    # tests/test_seed.py), so the doctor agrees with the draft rather than raising it.
    screening = _screening(
        db,
        ayaan,
        _user(db, "parent@demo.bd"),
        age_months=26,
        when=utcnow() - timedelta(days=10),
        profile="elevated",
        worried=True,
    )
    _approve(
        db,
        screening,
        ayaan,
        doctor,
        RiskClass.high,
        AYAAN_NARRATIVE,
        AYAAN_STRENGTHS,
        ["recommendations.class.high", "recommendations.hearing_test"],
        clinical_note=(
            "Reduced responses on every task, consistent with the questionnaire; capture "
            "quality good. Agrees with the draft. Expedite: 26 months, so assessment and early "
            "intervention should not wait. Hearing test alongside."
        ),
        when=utcnow() - timedelta(days=9),
    )
    return 1


def _enrol_on_panel(db: Session, doctor: User) -> None:
    if doctor.panel_reviewer_since is None:
        doctor.panel_reviewer_since = utcnow() - timedelta(days=150)
    db.commit()


def _screening(
    db: Session,
    child: Child,
    parent: User,
    *,
    age_months: int,
    when: datetime,
    profile: Profile,
    worried: bool,
) -> Screening:
    """A complete screening: consent, every answer, every activity replayed, and the AI draft
    scored exactly as `POST /submit` would score it."""
    screening = _begin(db, child, parent, age_months=age_months, when=when, worried=worried)
    screening.is_demo = True
    cfg = load_config()
    for slug in FIXTURE_ORDER:
        session = fixture(profile, slug)  # type: ignore[arg-type]
        recording = Recording(
            frames=tuple(session.frames),
            markers=tuple(session.markers),
            audio_events=tuple(session.audio_events),
        )
        if slug == CALIBRATION:
            calibration = calibrate(recording, cfg)
            status, result = calibration.status, calibration.model_dump(mode="json")
        else:
            rows = {row.task: row for row in screening.tasks}
            scored = detect(TaskName(slug), None, recording, stored_calibration(rows, cfg), cfg)
            status, result = scored.status.value, scored.model_dump(mode="json")
        screening.tasks.append(
            ScreeningTask(
                task=slug,
                variant=None,
                status=status,
                demo=True,
                payload_json={
                    "frames": [f.model_dump(exclude_none=True) for f in recording.frames],
                    "markers": [m.model_dump(exclude_none=True) for m in recording.markers],
                    "audio_events": [e.model_dump() for e in recording.audio_events],
                    "device": {"camera": "front", "device_type": "laptop", "fps": 15},
                    "quality": {"mean_luma": 48 if profile == "noisy" else 128, "noise_db": -48},
                },
                result_json=result,
                created_at=when,
            )
        )
        db.flush()

    result = score_screening(screening, cfg)
    screening.result_json = result.model_dump(mode="json")
    screening.scoring_version = result.scoring_version
    screening.finalized_at = when
    screening.submitted_at = when
    screening.review_consent_at = when
    screening.review_consent_version = CURRENT_CONSENT_VERSION
    screening.status = ScreeningStatus.submitted
    db.commit()
    return screening


def _begin(
    db: Session, child: Child, parent: User, *, age_months: int, when: datetime, worried: bool
) -> Screening:
    """Part 1 done: consent given, every question answered, still `in_progress`. This is
    exactly where a parent stands when the activities are next."""
    screening = Screening(
        child_id=child.id,
        created_by=parent.id,
        locale=Locale.bn,
        age_months=age_months,
        informant=Informant.mother,
        consent_version=CURRENT_CONSENT_VERSION,
        consent_at=when,
        status=ScreeningStatus.in_progress,
        parent_note=(
            "নাম ধরে ডাকলে অনেক সময় সাড়া দেয় না। ঘুম কম হয়।" if worried else "তেমন কোনো চিন্তা নেই।"
        ),
        questionnaire_completed_at=when,
        created_at=when,
    )
    db.add(screening)
    db.flush()
    for item in load_questionnaire().shown_at(age_months):
        option, text = _answer_for(item, worried)
        db.add(
            ScreeningAnswer(
                screening_id=screening.id, item_id=item.id, option=option, other_text=text
            )
        )
    return screening


def _approve(
    db: Session,
    screening: Screening,
    child: Child,
    doctor: User,
    confirmed: RiskClass,
    narrative: str,
    strengths: str,
    steps: list[str],
    *,
    clinical_note: str,
    when: datetime,
) -> None:
    """Claims, decides and signs: the doctor's name is snapshotted onto the review."""
    review = ScreeningReview(
        screening_id=screening.id,
        attempt=1,
        submitted_at=screening.submitted_at or when,
        reviewer_id=doctor.id,
        claimed_at=when,
        decision=ReviewDecision.approved,
        decided_at=when,
        confirmed_class=confirmed,
        narrative=narrative,
        narrative_locale=Locale.en,
        strengths_text=strengths,
        next_steps_json=[{"key": key} for key in steps],
        clinical_note=clinical_note,
        signer_name=doctor.name,
        signer_registration_no=doctor.registration_no,
        signer_specialty=doctor.specialty,
        signer_organisation=doctor.organisation,
        ai_score=(screening.result_json or {}).get("score"),
        ai_class=(screening.result_json or {}).get("risk_class"),
        ai_scoring_version=screening.scoring_version,
        created_at=when,
    )
    db.add(review)
    screening.status = ScreeningStatus.approved
    screening.approved_at = when
    db.commit()
    logger.info("Demo report signed by %s (%s)", doctor.name, confirmed.value)


def _answer_for(item: Item, worried: bool) -> tuple[str, str | None]:
    """Calm or worried answers, using only options the item actually offers."""
    if not worried:
        calm = {"freq": "usually", "communication": "sentences", "regression": "no"}
        return calm.get(item.type, "yes_normal"), None
    if item.type == "freq":
        return "rarely", None
    worried_map = {"communication": "single_words", "regression": "no"}
    option = worried_map.get(item.type, "no")
    if not item.accepts(option):
        return (NOT_SURE if NOT_SURE in item.options else OTHER), None
    return option, None


def _child(db: Session, code: str) -> Child | None:
    return db.scalar(select(Child).where(Child.code == code))


def _user(db: Session, email: str) -> User:
    user = db.scalar(select(User).where(User.email == email))
    assert user is not None, f"seed order: {email} must exist first"
    assert user.role in (Role.parent, Role.specialist)
    return user
