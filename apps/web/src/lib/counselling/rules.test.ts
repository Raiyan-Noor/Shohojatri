import assert from "node:assert/strict";
import { test } from "node:test";

import { chromeIntentUrl, inAppBrowser, isAndroid } from "../calls/browser.ts";
import { bdDay, briefReadable, phaseOf, slotsByDay, sortBookings } from "./rules.ts";

const booking = (state: string, startsAt: string) => {
  const start = new Date(startsAt).getTime();
  return {
    state,
    starts_at: startsAt,
    join_opens_at: new Date(start - 10 * 60_000).toISOString(),
    join_closes_at: new Date(start + 35 * 60_000).toISOString(),
  };
};

test("a booking's phase follows its join window", () => {
  const b = booking("confirmed", "2026-12-07T12:00:00Z");
  assert.equal(phaseOf(b, new Date("2026-12-07T11:49:00Z")), "upcoming");
  assert.equal(phaseOf(b, new Date("2026-12-07T11:50:00Z")), "joinable");
  assert.equal(phaseOf(b, new Date("2026-12-07T12:34:59Z")), "joinable");
  assert.equal(phaseOf(b, new Date("2026-12-07T12:35:00Z")), "settling");
  assert.equal(phaseOf(booking("held", b.starts_at), new Date()), "paying");
  assert.equal(phaseOf(booking("completed", b.starts_at), new Date()), "ended");
});

test("live bookings come first, soonest first; then the rest, newest first", () => {
  const now = new Date("2026-12-07T09:00:00Z");
  const sorted = sortBookings(
    [
      booking("completed", "2026-12-01T12:00:00Z"),
      booking("confirmed", "2026-12-09T12:00:00Z"),
      booking("cancelled_by_parent", "2026-12-05T12:00:00Z"),
      booking("confirmed", "2026-12-08T12:00:00Z"),
    ],
    now,
  );
  assert.deepEqual(
    sorted.map((b) => b.starts_at.slice(0, 10)),
    ["2026-12-08", "2026-12-09", "2026-12-05", "2026-12-01"],
  );
});

test("slots are grouped by the day in Dhaka, not the device's", () => {
  // 18:30 UTC is 00:30 the next day in Dhaka.
  assert.equal(bdDay("2026-12-07T18:30:00Z"), "2026-12-08");
  assert.deepEqual(slotsByDay(["2026-12-07T18:30:00Z", "2026-12-07T12:00:00Z"]), [
    { day: "2026-12-07", slots: ["2026-12-07T12:00:00Z"] },
    { day: "2026-12-08", slots: ["2026-12-07T18:30:00Z"] },
  ]);
});

test("in-app browsers are recognised", () => {
  const messenger =
    "Mozilla/5.0 (Linux; Android 12; SM-A125F Build/SP1A; wv) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36 [FB_IAB/Orca-Android;FBAV/440.0.0]";
  const facebookIos =
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 [FBAN/FBIOS;FBAV/440.0]";
  const chrome =
    "Mozilla/5.0 (Linux; Android 12; SM-A125F) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36";
  assert.equal(inAppBrowser(messenger), "messenger");
  assert.equal(inAppBrowser(facebookIos), "facebook");
  assert.equal(inAppBrowser(chrome), null);
  assert.equal(isAndroid(chrome), true);
  assert.equal(isAndroid(facebookIos), false);
});

test("the Chrome intent keeps the page and its query", () => {
  assert.equal(
    chromeIntentUrl("https://shohojatri.app/bn/counselling/bookings/7/call?x=1"),
    "intent://shohojatri.app/bn/counselling/bookings/7/call?x=1#Intent;scheme=https;package=com.android.chrome;end",
  );
});

test("the brief is readable while the session goes ahead, until a day after it ends", () => {
  const ends_at = "2026-12-07T12:20:00Z";
  const shared = { state: "confirmed", ends_at, share_brief: true };
  assert.equal(briefReadable(shared, new Date("2026-12-01T00:00:00Z")), true);
  assert.equal(
    briefReadable({ ...shared, state: "completed" }, new Date("2026-12-08T12:20:00Z")),
    true,
  );
  assert.equal(
    briefReadable({ ...shared, state: "completed" }, new Date("2026-12-08T12:20:01Z")),
    false,
  );
  assert.equal(
    briefReadable({ ...shared, share_brief: false }, new Date("2026-12-07T12:00:00Z")),
    false,
  );
  assert.equal(
    briefReadable({ ...shared, state: "cancelled_by_parent" }, new Date("2026-12-07T12:00:00Z")),
    false,
  );
});
