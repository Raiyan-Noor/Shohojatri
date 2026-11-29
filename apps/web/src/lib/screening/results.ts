import type { components } from "@/lib/api/schema";

/**
 * The one place report types are named. The API splits one `ReportOut` into three models, so
 * this file absorbs the rename and every report component keeps importing from here.
 *
 * `ClinicalReport` is the only one with a `result` — the AI draft, with the 0-100 score. The
 * parent's report and referral sheet have no field for it at all, which is what makes a leak
 * a compile error rather than a code review.
 */
export type ClinicalReport = components["schemas"]["ClinicalReportOut"];
export type ParentReport = components["schemas"]["ParentReportOut"];
export type ReferralSheet = components["schemas"]["ReferralSheetOut"];
export type PendingReport = components["schemas"]["PendingReportOut"];
export type SignedBy = components["schemas"]["SignedByOut"];
export type Verdict = components["schemas"]["DoctorVerdict"];
export type NextStep = components["schemas"]["NextStepOut"];

export type ReportItem = components["schemas"]["ReportItem"];
export type ReferralItem = components["schemas"]["ReferralItem"];
export type RiskResult = components["schemas"]["RiskResult"];
export type RiskClass = components["schemas"]["RiskClass"];
export type Finding = components["schemas"]["Finding"];
export type TaskResult = components["schemas"]["TaskResult"];
export type ScoreBand = components["schemas"]["ScoreBand"];
export type Share = components["schemas"]["ShareOut"];
export type SharedReport = components["schemas"]["SharedReportOut"];
export type TaskSlug = components["schemas"]["TaskOut"]["task"];
export type ScoredTask = TaskResult["task"];

/** Anything with the questionnaire table and the capture-quality table: the clinician report
 *  and the referral sheet. Findings resolve their `source` against it. */
export type TabledReport = ClinicalReport | ReferralSheet;

/** Ascending, as the gauge draws them (SCREENING_SPEC §6.2). */
export const RISK_ORDER: readonly RiskClass[] = ["low", "moderate", "elevated", "high"];

/** The parent-facing game name for each scored task (messages: screening.activities.games). */
export const TASK_GAME = {
  rtn: "nameCall",
  joint_attention: "point",
  imitation: "copy",
  gaze_preference: "look",
  free_play: "freePlay",
} as const satisfies Record<ScoredTask, string>;

/** Setup-check threshold (SCREENING_SPEC §4.2): below it, the report says "not enough light". */
export const LOW_LIGHT_LUMA = 60;

export const resultPath = (screeningId: number) => `/screening/${screeningId}/result`;
export const submitPath = (screeningId: number) => `/screening/${screeningId}/submit`;
export const pendingPath = (screeningId: number) => `/screening/${screeningId}/submitted`;
export const retakePath = (screeningId: number) => `/screening/${screeningId}/retake`;
export const resultsChatPath = (screeningId: number) => `/screening/${screeningId}/chat`;
export const parentReportPath = (screeningId: number) => `/screenings/${screeningId}/report`;
export const referralPath = (screeningId: number) => `/screenings/${screeningId}/referral`;
export const clinicianReportPath = (screeningId: number) => `/screenings/${screeningId}/clinician`;
export const sharePath = (token: string) => `/share/${token}`;

/** Findings name the child; a source that is an item id (q07) points at a questionnaire item. */
export function itemOf(report: TabledReport, finding: Finding): ReferralItem | undefined {
  return report.items.find((item) => item.item_id === finding.source);
}

/** Why a task wasn't counted, preferring what the parent can fix ("not enough light"). */
export function excludedReason(report: TabledReport, task: TaskResult): string | null {
  const luma = report.tasks.find((t) => t.task === task.task)?.quality?.mean_luma;
  if (task.quality.reason !== "skipped" && luma != null && luma < LOW_LIGHT_LUMA) {
    return "low_light";
  }
  return task.quality.reason ?? null;
}

/** The doctor's next steps render bilingually when they are a canned `recommendations.*` key,
 *  and as written when the doctor typed them. */
export function isCannedStep(step: NextStep): step is NextStep & { key: string } {
  return typeof step.key === "string" && step.key.length > 0;
}
