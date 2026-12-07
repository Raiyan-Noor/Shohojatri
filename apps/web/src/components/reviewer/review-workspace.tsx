"use client";

import { ArrowLeft, Check, FileText, Lock, Undo2 } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { QueryView } from "@/components/app/query-view";
import { ClinicianReport } from "@/components/reports/clinician-report";
import { DoctorSignature } from "@/components/results/doctor-signature";
import { Button, buttonClasses } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmSheet } from "@/components/ui/confirm-sheet";
import { Sheet } from "@/components/ui/sheet";
import { TextAreaField } from "@/components/ui/text-field";
import { useErrorMessage } from "@/lib/api/error-message";
import { useFormatAge } from "@/lib/children/queries";
import { Link, useRouter } from "@/lib/i18n/navigation";
import { useReleaseReview, useReview, useWithdrawReview } from "@/lib/reviews/queries";
import {
  claimHoursLeft,
  isClaimExpiring,
  reviewsPath,
  type ReviewDraft,
} from "@/lib/reviews/rules";
import { ageInMonths } from "@/lib/dates";

import { ClipsPanel } from "./clips-panel";
import { RetakeSheet, SignSheet } from "./sign-sheet";
import { initialVerdict, VerdictForm, type VerdictState } from "./verdict-form";

/**
 * `/reviews/[id]`: the doctor's workspace (SCREENING_SPEC §8).
 *
 * Two columns from `lg` up — the child's details and the games' videos on the left, the AI
 * draft and the verdict on the right — stacked on a phone. Desktop-first, because doctors
 * review on a laptop.
 *
 * The AI-draft panel is **the existing clinician report**, rendered inline: 698 lines of exactly
 * the right content, instead of a second draft view built from scratch.
 */
export function ReviewWorkspace({ reviewId }: { reviewId: number }) {
  const query = useReview(reviewId);
  return <QueryView query={query}>{(draft) => <Workspace draft={draft} />}</QueryView>;
}

function Workspace({ draft }: { draft: ReviewDraft }) {
  const t = useTranslations("review");
  const router = useRouter();
  const [state, setState] = useState<VerdictState>(() => initialVerdict(draft));
  const [signing, setSigning] = useState(false);
  const [retaking, setRetaking] = useState(false);
  const [releasing, setReleasing] = useState(false);
  const decided = draft.decision !== null;

  return (
    <div className="flex w-full flex-col gap-5">
      <header className="flex flex-wrap items-center gap-3">
        <Link
          href={reviewsPath}
          className="inline-flex min-h-12 items-center gap-2 font-semibold text-text-link hover:underline"
        >
          <ArrowLeft aria-hidden className="size-5" />
          {t("backToQueue")}
        </Link>
        <span className="ms-auto font-mono text-caption text-text-3">#{draft.id}</span>
      </header>

      <ClaimBanner draft={draft} />

      <div className="grid items-start gap-6 lg:grid-cols-2">
        <div className="flex flex-col gap-5">
          <ChildFacts draft={draft} />
          <ClipsPanel reviewId={draft.id} />
          {!decided && (
            <Button
              variant="ghost"
              icon={Undo2}
              className="self-start"
              onClick={() => setReleasing(true)}
            >
              {t("release")}
            </Button>
          )}
        </div>

        <div className="flex flex-col gap-5">
          <DraftPanel draft={draft} />
          {decided ? (
            <DecidedCard draft={draft} />
          ) : (
            <VerdictForm
              draft={draft}
              state={state}
              onChange={setState}
              onSign={() => setSigning(true)}
              onRetake={() => setRetaking(true)}
            />
          )}
        </div>
      </div>

      {signing && <SignSheet draft={draft} state={state} onClose={() => setSigning(false)} />}
      {retaking && <RetakeSheet draft={draft} onClose={() => setRetaking(false)} />}
      {releasing && (
        <ReleaseConfirm
          draft={draft}
          onDone={() => router.push(reviewsPath)}
          onClose={() => setReleasing(false)}
        />
      )}
    </div>
  );
}

function ClaimBanner({ draft }: { draft: ReviewDraft }) {
  const t = useTranslations("review");
  const hours = claimHoursLeft(draft.claim_expires_at);
  const expiring = isClaimExpiring(draft.claim_expires_at);
  if (draft.decision) return null;
  return (
    <div className="flex flex-col gap-1.5 rounded-md bg-n-50 px-4 py-3 text-small leading-[1.6] text-text-2">
      <p className="m-0 flex items-start gap-2">
        <Lock aria-hidden className="mt-0.5 size-4 shrink-0 text-teal-deep" />
        {t("privacy")}
      </p>
      {hours !== null && (
        <p className={expiring ? "m-0 font-semibold text-amber-ink" : "m-0"}>
          {expiring ? t("claimExpiringSoon", { hours }) : t("claimExpires", { hours })}
        </p>
      )}
    </div>
  );
}

function ChildFacts({ draft }: { draft: ReviewDraft }) {
  const t = useTranslations("review");
  const format = useFormatter();
  const formatAge = useFormatAge();
  const tSex = useTranslations("report.clinician.sex");
  const months = ageInMonths(draft.child.dob);
  return (
    <Card className="flex flex-col gap-1">
      <span className="text-small text-text-2">{t("childTitle")}</span>
      <b className="font-display text-h3 text-navy">{draft.child.name}</b>
      <span className="text-small text-text-2">
        {formatAge(months)} · {format.dateTime(new Date(draft.child.dob), { dateStyle: "long" })}
        {draft.child.sex ? ` · ${tSex(draft.child.sex)}` : ""}
      </span>
    </Card>
  );
}

/** The app's draft. It opens in its own scrolling popup: inline, the full report is so tall it
 *  pushed the doctor's own conclusion off the screen. */
function DraftPanel({ draft }: { draft: ReviewDraft }) {
  const t = useTranslations("review.draftPanel");
  const [open, setOpen] = useState(false);
  return (
    <section className="flex flex-col gap-2 rounded-lg border border-border-1 p-4">
      <h2 className="m-0 font-display text-[19px] font-bold text-navy">{t("title")}</h2>
      <p className="m-0 text-small text-text-2">{t("subtitle")}</p>
      <Button
        size="sm"
        variant="secondary"
        icon={FileText}
        className="self-start"
        onClick={() => setOpen(true)}
      >
        {t("open")}
      </Button>
      <Sheet
        open={open}
        size="wide"
        title={t("title")}
        closeLabel={t("close")}
        onClose={() => setOpen(false)}
      >
        <ClinicianReport report={draft.report} />
      </Sheet>
    </section>
  );
}

function DecidedCard({ draft }: { draft: ReviewDraft }) {
  const t = useTranslations("review.decided");
  const tReview = useTranslations("review");
  const errorMessage = useErrorMessage();
  const withdraw = useWithdrawReview(draft.id);
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");

  return (
    <Card className="flex flex-col gap-3">
      <p className="m-0 flex items-start gap-2 font-semibold text-leaf-ink">
        <Check aria-hidden className="mt-0.5 size-5 shrink-0" />
        {draft.decision === "approved" ? t("approved") : t("retake")}
      </p>
      {draft.signed_by && <DoctorSignature signedBy={draft.signed_by} />}
      {draft.signed_by && draft.signed_by.revoked_at === null && (
        <>
          {open ? (
            <div className="flex flex-col gap-2">
              <TextAreaField
                label={t("revokeReason")}
                rows={3}
                value={reason}
                onChange={(event) => setReason(event.target.value)}
              />
              <p className="m-0 text-small text-text-2">{t("revokeBody")}</p>
              <div className="flex gap-2">
                <Button
                  variant="danger"
                  loading={withdraw.isPending}
                  disabled={reason.trim().length < 10}
                  onClick={() =>
                    withdraw.mutate(reason.trim(), { onSuccess: () => setOpen(false) })
                  }
                >
                  {t("revokeConfirm")}
                </Button>
                <Button variant="ghost" onClick={() => setOpen(false)}>
                  {t("revokeCancel")}
                </Button>
              </div>
              {withdraw.isError && (
                <p className="m-0 text-small text-danger">{errorMessage(withdraw.error)}</p>
              )}
            </div>
          ) : (
            <Button variant="ghost" className="self-start" onClick={() => setOpen(true)}>
              {t("revoke")}
            </Button>
          )}
        </>
      )}
      <Link href={reviewsPath} className={buttonClasses({ variant: "secondary", block: true })}>
        {tReview("backToQueue")}
      </Link>
    </Card>
  );
}

function ReleaseConfirm({
  draft,
  onDone,
  onClose,
}: {
  draft: ReviewDraft;
  onDone: () => void;
  onClose: () => void;
}) {
  const t = useTranslations("review");
  const errorMessage = useErrorMessage();
  const release = useReleaseReview(draft.id);
  return (
    <ConfirmSheet
      title={t("releaseTitle")}
      body={t("releaseBody")}
      confirmLabel={t("releaseConfirm")}
      cancelLabel={t("releaseCancel")}
      icon={Undo2}
      danger
      busy={release.isPending}
      error={release.isError ? errorMessage(release.error) : undefined}
      onConfirm={() => release.mutate(undefined, { onSuccess: onDone })}
      onClose={onClose}
    />
  );
}
