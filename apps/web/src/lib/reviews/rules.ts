import type { components } from "@/lib/api/schema";

export type QueueItem = components["schemas"]["QueueItem"];
export type ReviewDraft = components["schemas"]["ReviewDraftOut"];
export type NextStep = components["schemas"]["NextStep"];
export type PanelStats = components["schemas"]["PanelStats"];
export type PanelReviewer = components["schemas"]["PanelReviewerOut"];
export type RiskClass = components["schemas"]["RiskClass"];

export const reviewsPath = "/reviews";
export const myReviewsPath = "/reviews/mine";
export const reviewPath = (reviewId: number) => `/reviews/${reviewId}`;

/** Must match `narrative` in apps/api/app/schemas/reviews.py. The form shows the count. */
export const NARRATIVE_MIN = 50;
export const NARRATIVE_MAX = 4000;

/** Canned next steps, from the `recommendations.*` keys the scoring engine already uses — so
 *  the most actionable part of the report renders in the parent's own language and only the
 *  free narrative is single-language. */
export const NEXT_STEP_KEYS = [
  "recommendations.class.low",
  "recommendations.class.moderate",
  "recommendations.class.elevated",
  "recommendations.class.high",
  "recommendations.hearing_test",
  "recommendations.regression",
] as const;

export const RISK_CLASSES: readonly RiskClass[] = ["low", "moderate", "elevated", "high"];

/** How long is left on a claim, in whole hours, or null when it never expires. */
export function claimHoursLeft(expiresAt: string | null, now = Date.now()): number | null {
  if (!expiresAt) return null;
  const left = new Date(expiresAt).getTime() - now;
  return Math.max(Math.ceil(left / 3_600_000), 0);
}

export function isClaimExpiring(expiresAt: string | null, now = Date.now()): boolean {
  const left = claimHoursLeft(expiresAt, now);
  return left !== null && left <= 4;
}

/** How a queue row is labelled: the oldest wait is what a reviewer should pick up first. */
export type Urgency = "today" | "waiting" | "overdue";

export function urgencyOf(waitingDays: number): Urgency {
  if (waitingDays >= 3) return "overdue";
  return waitingDays >= 1 ? "waiting" : "today";
}

/** Whether the verdict form is complete enough for the sign sheet to open. */
export function canSign(draft: {
  confirmed_class: RiskClass | null;
  narrative: string | null;
  next_steps: NextStep[];
}): boolean {
  const narrative = (draft.narrative ?? "").trim();
  return (
    draft.confirmed_class !== null &&
    narrative.length >= NARRATIVE_MIN &&
    narrative.length <= NARRATIVE_MAX &&
    draft.next_steps.some((step) => step.key || step.text?.trim())
  );
}

/** Where a reviewer lands for a given review state. */
export function reviewRouteFor(draft: { id: number; decision: string | null }): string {
  return draft.decision ? myReviewsPath : reviewPath(draft.id);
}
