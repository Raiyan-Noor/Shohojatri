"use client";

import { Signature } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { FormAlert } from "@/components/auth/auth-screen";
import {
  DoctorStrengths,
  NextSteps,
  NoScoreNote,
  useVerdictMeaning,
  VerdictHeadline,
} from "@/components/results/verdict-parts";
import { Button } from "@/components/ui/button";
import { ChoiceCard } from "@/components/ui/choice-card";
import { Sheet } from "@/components/ui/sheet";
import { TextAreaField } from "@/components/ui/text-field";
import { useErrorMessage } from "@/lib/api/error-message";
import { useApproveReview, useRequestRetake } from "@/lib/reviews/queries";
import type { ReviewDraft } from "@/lib/reviews/rules";
import { type ScoredTask, TASK_GAME } from "@/lib/screening/results";

import type { VerdictState } from "./verdict-form";

/**
 * "Sign this report" shows **exactly what the parent will see**, built from the same components
 * the parent's result screen uses — so a doctor can never sign something they have not read in
 * its final form. Signing means their name goes on it; there is no key and nothing to verify.
 */
export function SignSheet({
  draft,
  state,
  onClose,
}: {
  draft: ReviewDraft;
  state: VerdictState;
  onClose: () => void;
}) {
  const t = useTranslations("review.signSheet");
  const errorMessage = useErrorMessage();
  const approve = useApproveReview(draft.id);
  const [confirmed, setConfirmed] = useState(false);

  // A preview of the verdict as the parent's components take it.
  const verdict = {
    confirmed_class: state.confirmedClass!,
    narrative: state.narrative.trim(),
    narrative_locale: state.narrativeLocale,
    strengths_text: state.strengths.trim() || null,
    // The generated NextStep has optional fields; DoctorVerdict wants them explicit.
    next_steps: state.steps
      .filter((step) => step.key || step.text?.trim())
      .map((step) => ({ key: step.key ?? null, text: step.text ?? null })),
    reviewed_at: new Date().toISOString(),
  };
  const { meaning, support } = useVerdictMeaning(verdict, draft.child.name);

  return (
    <Sheet
      open
      title={t("title")}
      onClose={onClose}
      closeLabel={t("cancel")}
      footer={
        <>
          <Button
            block
            icon={Signature}
            disabled={!confirmed}
            loading={approve.isPending}
            onClick={() =>
              approve.mutate(
                {
                  confirmed_class: verdict.confirmed_class,
                  narrative: verdict.narrative,
                  narrative_locale: verdict.narrative_locale,
                  next_steps: verdict.next_steps,
                  strengths_text: verdict.strengths_text,
                  clinical_note: state.clinicalNote.trim() || null,
                  confirm: true,
                },
                { onSuccess: onClose },
              )
            }
          >
            {t("sign")}
          </Button>
          <Button block variant="ghost" onClick={onClose}>
            {t("cancel")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <p className="m-0 text-small text-text-2">{t("subtitle")}</p>

        <div className="flex flex-col items-center gap-2 rounded-leaf border border-navy-100 bg-(image:--sj-gradient-sky) px-4 py-4 text-center">
          <VerdictHeadline verdict={verdict} />
          {support && <p className="m-0 font-semibold text-leaf-ink">{support}</p>}
          <NoScoreNote />
        </div>

        <p className="m-0 leading-[1.7]">{meaning}</p>

        <blockquote
          lang={verdict.narrative_locale}
          className="m-0 border-s-[3px] border-navy-100 ps-4 leading-[1.75] whitespace-pre-line text-pretty"
        >
          {verdict.narrative}
        </blockquote>

        <DoctorStrengths verdict={verdict} />
        <NextSteps verdict={verdict} name={draft.child.name} />

        <div className="flex flex-col gap-1 rounded-md bg-n-50 px-4 py-3">
          <span className="text-small text-text-2">{t("signatureTitle")}</span>
          <b>{draft.signed_by?.signer_name ?? draft.child.name}</b>
        </div>

        <ChoiceCard
          name="sign-confirm"
          value="yes"
          label={t("confirm")}
          multi
          selected={confirmed}
          onSelect={() => setConfirmed((on) => !on)}
        />
        {approve.isError && <FormAlert message={errorMessage(approve.error)} />}
      </div>
    </Sheet>
  );
}

/** "Please do these again": the doctor could not tell from what was sent. */
export function RetakeSheet({ draft, onClose }: { draft: ReviewDraft; onClose: () => void }) {
  const t = useTranslations("review.retakeSheet");
  const tGames = useTranslations("screening.activities.games");
  const errorMessage = useErrorMessage();
  const retake = useRequestRetake(draft.id);
  const [tasks, setTasks] = useState<string[]>([]);
  const [reason, setReason] = useState("");
  const [showError, setShowError] = useState(false);

  const candidates = draft.report.tasks.filter((task) => task.task !== "calibration");

  return (
    <Sheet
      open
      title={t("title")}
      onClose={onClose}
      closeLabel={t("cancel")}
      footer={
        <>
          <Button
            block
            loading={retake.isPending}
            onClick={() => {
              if (tasks.length === 0) {
                setShowError(true);
                return;
              }
              retake.mutate({ tasks, reason, clinical_note: null }, { onSuccess: onClose });
            }}
          >
            {t("submit")}
          </Button>
          <Button block variant="ghost" onClick={onClose}>
            {t("cancel")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <p className="m-0 text-small text-text-2">{t("subtitle")}</p>
        <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
          <legend className="mb-1 p-0 font-semibold">{t("tasks")}</legend>
          {candidates.map((task) => (
            <ChoiceCard
              key={task.task}
              name="retake-task"
              value={task.task}
              label={tGames(TASK_GAME[task.task as ScoredTask] ?? "nameCall")}
              multi
              selected={tasks.includes(task.task)}
              onSelect={() => {
                setShowError(false);
                setTasks((current) =>
                  current.includes(task.task)
                    ? current.filter((slug) => slug !== task.task)
                    : [...current, task.task],
                );
              }}
            />
          ))}
        </fieldset>
        {showError && <FormAlert message={t("needTask")} />}
        <TextAreaField
          label={t("reason")}
          hint={t("reasonHint")}
          rows={4}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        />
        {retake.isError && <FormAlert message={errorMessage(retake.error)} />}
      </div>
    </Sheet>
  );
}
