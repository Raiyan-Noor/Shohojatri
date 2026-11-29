import type { components } from "@/lib/api/schema";

export type Screening = components["schemas"]["ScreeningOut"];
export type ScreeningSummary = components["schemas"]["ScreeningSummary"];
export type ScreeningStatus = components["schemas"]["ScreeningStatus"];
export type QuestionItem = components["schemas"]["ItemOut"];
export type SavedAnswer = components["schemas"]["AnswerOut"];
export type OtherMapping = components["schemas"]["OtherMappingOut"];
export type Informant = components["schemas"]["Informant"];

/**
 * Version of the consent text in messages (screening.consent). Change it whenever that text
 * changes, and add the new version to CONSENT_VERSIONS in apps/api/app/core/screenings.py.
 *
 * Version 3 is the one that says camera and microphone stay on this device and only
 * measurements are sent. (Version 2 briefly promised the opposite — short clips uploaded for a
 * doctor to watch — and is retired, not reused.) The API refuses to accept consent or submit
 * under anything it does not list, so an old cached web build cannot promise the wrong thing.
 */
export const CONSENT_VERSION = "screening-consent-3";

export const INFORMANTS: readonly Informant[] = ["mother", "father", "other_caregiver"];

/** Mirrors `eligibility` in apps/api/app/scoring/config.yaml (SCREENING_SPEC §2). The API
 *  enforces it; the form uses it to explain before the parent submits. */
export const AGE_RANGE = { min: 12, designedMin: 16, designedMax: 48, max: 72 } as const;

export type AgeFit = "blocked" | "younger" | "older" | "ok";

export function ageFit(months: number): AgeFit {
  if (months < AGE_RANGE.min || months > AGE_RANGE.max) return "blocked";
  if (months < AGE_RANGE.designedMin) return "younger";
  if (months > AGE_RANGE.designedMax) return "older";
  return "ok";
}

/** The parent can still change this screening. */
export function isEditable(status: ScreeningStatus): boolean {
  return status === "in_progress";
}

/** Waiting for a doctor: there is no result to show yet, only "Pending". */
export function isWaiting(status: ScreeningStatus): boolean {
  return status === "submitted" || status === "in_review";
}

/**
 * Where a parent picks up a screening. The single source of truth for "where does this
 * screening resume", used by the result screen's redirect and by the home cards.
 */
export function resumePath(screening: Screening): string {
  const base = `/screening/${screening.id}`;
  if (screening.status === "approved") return `${base}/result`;
  if (isWaiting(screening.status)) return `${base}/submitted`;
  if (screening.status === "retake_requested") return `${base}/retake`;
  if (!screening.consent_at) return `${base}/consent`;
  const final = new Set(screening.answers.filter((a) => a.final).map((a) => a.item_id));
  const next = screening.items.findIndex((item) => !final.has(item.id));
  if (next >= 0) return `${base}/questions/${next + 1}`;
  if (!screening.questionnaire_completed_at) return `${base}/note`;
  // Every activity done (or skipped): the submit step, where the parent agrees to the review.
  return screening.tasks.length > 0 ? `${base}/submit` : `${base}/activities`;
}

/** Where a *summary* (no items or answers) resumes: the home and timeline cards. */
export function summaryPath(summary: ScreeningSummary): string {
  const base = `/screening/${summary.id}`;
  if (summary.status === "approved") return `${base}/result`;
  if (isWaiting(summary.status)) return `${base}/submitted`;
  if (summary.status === "retake_requested") return `${base}/retake`;
  if (!summary.consent_at) return `${base}/consent`;
  return summary.questionnaire_completed_at ? `${base}/activities` : `${base}/questions/1`;
}

export const questionPath = (screeningId: number, n: number) =>
  `/screening/${screeningId}/questions/${n}`;
