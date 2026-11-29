import assert from "node:assert/strict";
import { test } from "node:test";

import {
  canSign,
  claimHoursLeft,
  isClaimExpiring,
  myReviewsPath,
  NARRATIVE_MIN,
  reviewPath,
  reviewRouteFor,
  urgencyOf,
} from "./rules.ts";

const NOW = Date.parse("2026-11-27T10:00:00Z");
const inHours = (n: number) => new Date(NOW + n * 3_600_000).toISOString();

test("claim expiry counts whole hours and never goes negative", () => {
  assert.equal(claimHoursLeft(inHours(24), NOW), 24);
  assert.equal(claimHoursLeft(inHours(0.5), NOW), 1);
  assert.equal(claimHoursLeft(inHours(-5), NOW), 0);
  assert.equal(claimHoursLeft(null, NOW), null);
});

test("a claim with four hours left is flagged as expiring", () => {
  assert.equal(isClaimExpiring(inHours(24), NOW), false);
  assert.equal(isClaimExpiring(inHours(4), NOW), true);
  assert.equal(isClaimExpiring(inHours(0), NOW), true);
  assert.equal(isClaimExpiring(null, NOW), false);
});

test("urgency comes from the wait, so the oldest is picked up first", () => {
  assert.equal(urgencyOf(0), "today");
  assert.equal(urgencyOf(1), "waiting");
  assert.equal(urgencyOf(2), "waiting");
  assert.equal(urgencyOf(3), "overdue");
  assert.equal(urgencyOf(9), "overdue");
});

test("the sign sheet opens only on a complete verdict", () => {
  const full = {
    confirmed_class: "elevated" as const,
    narrative: "x".repeat(NARRATIVE_MIN),
    next_steps: [{ key: "recommendations.class.elevated", text: null }],
  };
  assert.equal(canSign(full), true);
  assert.equal(canSign({ ...full, confirmed_class: null }), false);
  assert.equal(canSign({ ...full, narrative: "too short" }), false);
  assert.equal(canSign({ ...full, narrative: null }), false);
  assert.equal(canSign({ ...full, next_steps: [] }), false);
  // Whitespace is not a next step, and is not a narrative either.
  assert.equal(canSign({ ...full, next_steps: [{ key: null, text: "   " }] }), false);
  assert.equal(canSign({ ...full, narrative: " ".repeat(NARRATIVE_MIN + 10) }), false);
  // The doctor's own words count as a next step.
  assert.equal(canSign({ ...full, next_steps: [{ key: null, text: "Hearing test" }] }), true);
});

test("a decided review routes to the reviewer's own list, not the workspace", () => {
  assert.equal(reviewRouteFor({ id: 7, decision: null }), reviewPath(7));
  assert.equal(reviewRouteFor({ id: 7, decision: "approved" }), myReviewsPath);
  assert.equal(reviewRouteFor({ id: 7, decision: "retake" }), myReviewsPath);
});
