"""End-to-end smoke test of a deployment (docs/DEPLOY.md).

    python scripts/smoke_test.py https://shohojatri.vercel.app
    python scripts/smoke_test.py https://api.example.org
    python scripts/smoke_test.py http://localhost:8011 --keep

Works against the web app (through its /api/v1 rewrite) or the API directly. Standard library
only. Needs the demo data (SEED_DEMO=true).

It walks the whole AI-assisted narrative, including the crypto:

    health → log in as the parent → run a demo screening → submit it for review
      → log in as the panel doctor → claim it → approve and sign
      → back as the parent: the signed report, the referral sheet, a share link

Unless --keep is given, it then revokes the link and deletes the screening, so the demo account
looks as before.

Exit code 0 when every step passed.
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from typing import Any

PARENT = "parent@demo.bd"
DOCTOR = "doctor@demo.bd"  # Seeded on the review panel, with a real signing key.
PASSWORD = "demo1234"  # Seeded demo accounts (CLAUDE.md §10), not a secret.
CONSENT_VERSION = "screening-consent-3"  # apps/web/src/lib/screening/rules.ts
# Long enough for the API's 50-character floor, and worded as a real reviewer would.
NARRATIVE = (
    "Reviewed the recorded activities for this demo screening. Responses to name and to a "
    "pointing hand were delayed, and imitation was absent."
)
DEMO_TASKS = ("calibration", "rtn", "joint_attention", "imitation", "gaze_preference", "free_play")


class StepFailed(Exception):
    pass


class Client:
    def __init__(self, base_url: str, *, with_cookies: bool = True) -> None:
        self.base = base_url.rstrip("/") + "/api/v1"
        handlers = [urllib.request.HTTPCookieProcessor(CookieJar())] if with_cookies else []
        self.opener = urllib.request.build_opener(*handlers)

    def call(self, method: str, path: str, body: Any = None, expect: int = 200) -> Any:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data=data, method=method)
        request.add_header("Accept", "application/json")
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with self.opener.open(request, timeout=90) as response:
                status, raw = response.status, response.read()
        except urllib.error.HTTPError as error:
            status, raw = error.code, error.read()
        except urllib.error.URLError as error:
            raise StepFailed(f"{method} {path}: {error.reason}") from error
        if status != expect:
            raise StepFailed(f"{method} {path}: HTTP {status} (expected {expect}): {raw[:300]!r}")
        return json.loads(raw) if raw else None


def step(name: str) -> None:
    print(f"  • {name} …", end=" ", flush=True)


def ok(detail: str = "") -> None:
    print(f"ok{f' ({detail})' if detail else ''}")


def pick_child(api: Client) -> dict[str, Any]:
    """A seeded child with no unfinished screening (only one may be open at a time)."""
    for child in api.call("GET", "/children"):
        screenings = api.call("GET", f"/children/{child['id']}/screenings")
        if not any(s["status"] == "in_progress" for s in screenings):
            return child
    raise StepFailed("every child of the demo parent has an unfinished screening")


def answer_all(api: Client, screening: dict[str, Any]) -> None:
    for item in screening["items"]:
        options = item["options"]
        option = "not_sure" if "not_sure" in options else options[0]
        api.call("PUT", f"/screenings/{screening['id']}/answers/{item['id']}", {"option": option})


def run(base_url: str, keep: bool) -> None:
    api = Client(base_url)
    started = time.monotonic()

    step("health")
    health = api.call("GET", "/health")
    if health != {"status": "ok", "database": "ok"}:
        raise StepFailed(f"unexpected health response: {health}")
    ok()

    step(f"log in as {PARENT}")
    me = api.call("POST", "/auth/login", {"identifier": PARENT, "password": PASSWORD})
    ok(me["name"])

    step("create a demo screening")
    child = pick_child(api)
    screening = api.call(
        "POST",
        "/screenings",
        {"child_id": child["id"], "locale": "en", "informant": "mother"},
        expect=201,
    )
    sid = screening["id"]
    try:
        api.call("POST", f"/screenings/{sid}/consent", {"version": CONSENT_VERSION})
        answer_all(api, screening)
        api.call("POST", f"/screenings/{sid}/questionnaire", {"note": None})
        for task in DEMO_TASKS:
            demo = api.call("GET", f"/demo/screening-tasks/{task}")
            api.call("POST", f"/screenings/{sid}/tasks/{demo['task']}", demo["upload"])
        ok(f"screening {sid} for child {child['id']}, {len(DEMO_TASKS)} tasks")

        step("submit for review")
        submitted = api.call("POST", f"/screenings/{sid}/submit", {"review_consent": True})
        if submitted["status"] != "submitted":
            raise StepFailed(f"screening {sid} not submitted: {submitted['status']}")
        # The parent is told nothing about the draft, not even its class.
        for leaked in ("result", "score", "risk_class"):
            if leaked in submitted:
                raise StepFailed(f"GET /screenings/{sid} leaks {leaked!r} to the parent")
        pending = api.call("GET", f"/screenings/{sid}/pending")
        ok(f"queued, position {pending['queue_position']}")

        step("no report until a doctor signs")
        for path in ("report", "referral"):
            refused = api.call("GET", f"/screenings/{sid}/{path}", expect=409)
            if refused["error"]["code"] != "screening_not_approved":
                raise StepFailed(f"{path}: expected screening_not_approved")
        ok()

        step(f"log in as {DOCTOR} and claim it")
        doctor = Client(base_url)
        doctor.call("POST", "/auth/login", {"identifier": DOCTOR, "password": PASSWORD})
        queue = doctor.call("GET", "/reviews/queue")
        # An unclaimed row is queue metadata only: no child name, no AI class.
        for row in queue:
            for leaked in ("child", "child_name", "ai_class", "ai_score"):
                if leaked in row:
                    raise StepFailed(f"the review queue leaks {leaked!r} before a claim")
        # The queue is shared and the seed leaves a row in it, so claim *our* screening rather
        # than whatever is oldest.
        review_id = next(
            (row["id"] for row in queue if row["screening_id"] == sid and not row["claimed"]),
            None,
        )
        if review_id is None:
            raise StepFailed(f"screening {sid} is not claimable in the review queue")
        draft = doctor.call("POST", f"/reviews/{review_id}/claim")
        if draft["report"]["result"]["score"] is None:
            raise StepFailed("the reviewer cannot see the AI draft's score")
        ok(f"review {review_id}, draft class {draft['ai_class']}")

        step("approve and sign")
        signed = doctor.call(
            "POST",
            f"/reviews/{review_id}/approve",
            {
                "confirmed_class": "moderate",
                "narrative": NARRATIVE,
                "narrative_locale": "en",
                "next_steps": [{"key": "recommendations.class.moderate"}],
                "strengths_text": "Engaged with the toy throughout.",
                "confirm": True,
            },
        )
        signed_by = signed["signed_by"]
        if not signed_by:
            raise StepFailed("approve did not record who signed it")
        ok(f"signed by {signed_by['signer_name']} ({signed_by['signer_registration_no']})")

        step("parent report and referral sheet")
        report = api.call("GET", f"/screenings/{sid}/report")
        if report["verdict"]["confirmed_class"] != "moderate":
            raise StepFailed("the parent report does not carry the doctor's class")
        if "result" in report or "items" in report:
            raise StepFailed("the parent report carries clinician-only fields")
        referral = api.call("GET", f"/screenings/{sid}/referral")
        if "result" in referral or not referral["items"]:
            raise StepFailed("the referral sheet is wrong: it needs the answers, not the score")
        # The score is clinician-only: a parent asking for it gets 403, not a number.
        api.call("GET", f"/screenings/{sid}/clinical-report", expect=403)
        ok(f"signed by {report['signed_by']['signer_name']}, no score on either")

        step("share link")
        share = api.call("POST", f"/screenings/{sid}/shares", {"expires_in_days": 1}, expect=201)
        config = api.call("GET", "/client-config")
        anonymous = Client(base_url, with_cookies=False)
        shared = anonymous.call("GET", f"/share/{share['token']}")
        if not shared.get("report"):
            raise StepFailed("shared report has no content")
        if "result" in shared["report"]:
            raise StepFailed("the public share link carries the draft score")
        web = config["public_web_url"] or base_url.rstrip("/")
        ok(f"{web}/en/share/<token> opens without login, no score")
    finally:
        if not keep:
            step("clean up")
            for existing in api.call("GET", f"/screenings/{sid}/shares"):
                if existing["status"] == "active":
                    api.call("DELETE", f"/shares/{existing['id']}")
            api.call("DELETE", f"/screenings/{sid}")
            ok(f"screening {sid} deleted")

    step("SMS and OTP configuration")
    settings = api.call("GET", "/client-config")
    guest = Client(base_url, with_cookies=False)
    if settings.get("otp_available"):
        # Deliberately not exercised: a real code would charge whoever owns the number, on
        # every deploy check. Only the configuration is asserted (docs/DEPLOY.md).
        ok("AppLink configured; no code sent on purpose")
    else:
        refused = guest.call(
            "POST", "/auth/password-reset/request", {"phone": "01912345678"}, expect=503
        )
        if refused["error"]["code"] != "sms_unavailable":
            raise StepFailed(f"expected sms_unavailable, got {refused['error']['code']}")
        ok("AppLink not configured; reset by SMS correctly unavailable")

    step("district list")
    districts = guest.call("GET", "/districts")
    total = sum(len(codes) for codes in districts.values())
    if total != 64:
        raise StepFailed(f"expected 64 districts, got {total}")
    ok(f"{len(districts)} divisions, {total} districts")

    print(f"\nAll steps passed in {time.monotonic() - started:.1f} s.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("base_url", help="web app or API origin, e.g. https://example.vercel.app")
    parser.add_argument("--keep", action="store_true", help="keep the screening and share link")
    args = parser.parse_args()
    print(f"Smoke test against {args.base_url}")
    try:
        run(args.base_url, args.keep)
    except StepFailed as error:
        print(f"FAILED\n\n{error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
