"use client";

import { Check, Plus, RotateCcw, Signature, TriangleAlert, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { ChoiceCard } from "@/components/ui/choice-card";
import { RiskBadge } from "@/components/ui/risk-badge";
import { SelectField, TextAreaField, TextField } from "@/components/ui/text-field";
import { useSaveDraft } from "@/lib/reviews/queries";
import {
  canSign,
  NARRATIVE_MAX,
  NARRATIVE_MIN,
  NEXT_STEP_KEYS,
  type NextStep,
  RISK_CLASSES,
  type ReviewDraft,
  type RiskClass,
} from "@/lib/reviews/rules";

const AUTOSAVE_MS = 2000;
const TEMPLATES = ["one", "two", "three"] as const;

export type VerdictState = {
  confirmedClass: RiskClass | null;
  narrative: string;
  narrativeLocale: "bn" | "en";
  strengths: string;
  steps: NextStep[];
  clinicalNote: string;
};

export function initialVerdict(draft: ReviewDraft): VerdictState {
  return {
    confirmedClass: draft.confirmed_class,
    narrative: draft.narrative ?? "",
    narrativeLocale: draft.narrative_locale ?? "bn",
    strengths: draft.strengths_text ?? "",
    steps: draft.next_steps.length > 0 ? draft.next_steps : [],
    clinicalNote: draft.clinical_note ?? "",
  };
}

export function verdictComplete(state: VerdictState): boolean {
  return canSign({
    confirmed_class: state.confirmedClass,
    narrative: state.narrative,
    next_steps: state.steps,
  });
}

/**
 * The doctor's verdict (SCREENING_SPEC §8).
 *
 * The three starter templates per class are the single biggest determinant of whether a busy
 * doctor finishes a review, so they are first-class, editable, and labelled as a starting
 * point rather than an answer.
 *
 * Canned next steps come from the scoring engine's existing `recommendations.*` keys, which
 * means the most actionable part of the report renders in the parent's own language and only
 * the free narrative is single-language. That is most of the translation problem solved free.
 */
export function VerdictForm({
  draft,
  state,
  onChange,
  onSign,
  onRetake,
}: {
  draft: ReviewDraft;
  state: VerdictState;
  onChange: (next: VerdictState) => void;
  onSign: () => void;
  onRetake: () => void;
}) {
  const t = useTranslations("review.verdict");
  const tClasses = useTranslations("results.classes");
  const tSteps = useTranslations() as unknown as (key: string) => string;
  const save = useSaveDraft(draft.id);
  const complete = verdictComplete(state);

  const set = useCallback(
    (patch: Partial<VerdictState>) => onChange({ ...state, ...patch }),
    [onChange, state],
  );

  useAutosave(state, draft, save);

  const takenKeys = useMemo(
    () => new Set(state.steps.map((step) => step.key).filter(Boolean)),
    [state.steps],
  );

  return (
    <div className="flex flex-col gap-4">
      <h2 className="m-0 font-display text-h3 font-bold text-navy">{t("title")}</h2>

      <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
        <legend className="mb-1 p-0 font-semibold text-text-1">{t("classLabel")}</legend>
        <p className="m-0 text-small text-text-2">{t("classHint")}</p>
        <div className="grid gap-2 sm:grid-cols-2">
          {RISK_CLASSES.map((level) => (
            <ChoiceCard
              key={level}
              name="confirmed-class"
              value={level}
              label={tClasses(level)}
              selected={state.confirmedClass === level}
              onSelect={() => set({ confirmedClass: level })}
            />
          ))}
        </div>
        {state.confirmedClass && (
          <div className="self-start">
            <RiskBadge level={state.confirmedClass} label={tClasses(state.confirmedClass)} />
          </div>
        )}
      </fieldset>

      {/* Three starter templates per class: the single biggest determinant of whether a busy
          doctor finishes a review. Labelled as a starting point, never as the answer. */}
      {state.confirmedClass !== null && (
        <Templates
          level={state.confirmedClass}
          name={draft.child.name}
          onPick={(narrative) => set({ narrative })}
        />
      )}

      <TextAreaField
        label={t("narrative")}
        hint={`${t("narrativeHint")} · ${t("narrativeCount", {
          count: state.narrative.trim().length,
          min: NARRATIVE_MIN,
          max: NARRATIVE_MAX,
        })}`}
        rows={10}
        maxLength={NARRATIVE_MAX}
        value={state.narrative}
        onChange={(event) => set({ narrative: event.target.value })}
      />

      <SelectField
        label={t("narrativeLocale")}
        value={state.narrativeLocale}
        onChange={(event) => set({ narrativeLocale: event.target.value as "bn" | "en" })}
      >
        <option value="bn">বাংলা</option>
        <option value="en">English</option>
      </SelectField>

      <TextAreaField
        label={t("strengths")}
        hint={t("strengthsHint")}
        rows={3}
        value={state.strengths}
        onChange={(event) => set({ strengths: event.target.value })}
      />

      <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
        <legend className="mb-1 p-0 font-semibold text-text-1">{t("nextSteps")}</legend>
        <p className="m-0 text-small text-text-2">{t("nextStepsHint")}</p>
        <div className="flex flex-col gap-2">
          {NEXT_STEP_KEYS.map((key) => (
            <ChoiceCard
              key={key}
              name="next-step"
              value={key}
              label={tSteps(key)}
              multi
              selected={takenKeys.has(key)}
              onSelect={() =>
                set({
                  steps: takenKeys.has(key)
                    ? state.steps.filter((step) => step.key !== key)
                    : [...state.steps, { key, text: null }],
                })
              }
            />
          ))}
        </div>

        {state.steps
          .map((step, index) => [step, index] as const)
          .filter(([step]) => !step.key)
          .map(([step, index]) => (
            <div key={index} className="flex items-end gap-2">
              <div className="flex-1">
                <TextField
                  label={t("addStep")}
                  placeholder={t("stepPlaceholder")}
                  value={step.text ?? ""}
                  onChange={(event) =>
                    set({
                      steps: state.steps.map((existing, i) =>
                        i === index ? { key: null, text: event.target.value } : existing,
                      ),
                    })
                  }
                />
              </div>
              <Button
                variant="ghost"
                icon={X}
                aria-label={t("removeStep")}
                onClick={() => set({ steps: state.steps.filter((_, i) => i !== index) })}
              />
            </div>
          ))}
        <Button
          size="sm"
          variant="secondary"
          icon={Plus}
          className="self-start"
          onClick={() => set({ steps: [...state.steps, { key: null, text: "" }] })}
        >
          {t("addStep")}
        </Button>
      </fieldset>

      <TextAreaField
        label={t("clinicalNote")}
        hint={t("clinicalNoteHint")}
        rows={3}
        value={state.clinicalNote}
        onChange={(event) => set({ clinicalNote: event.target.value })}
      />

      <div className="flex flex-col gap-2">
        <span
          aria-live="polite"
          className={save.isError ? "text-small text-danger" : "text-small text-text-3"}
        >
          {save.isError
            ? t("saveFailed")
            : save.isPending
              ? t("saving")
              : draft.draft_saved_at
                ? t("saved")
                : ""}
        </span>
        <Button size="lg" block icon={Signature} disabled={!complete} onClick={onSign}>
          {t("sign")}
        </Button>
        {!complete && (
          <p className="m-0 flex items-start gap-2 text-small text-text-2">
            <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0 text-amber-ink" />
            {t("incomplete")}
          </p>
        )}
        <Button variant="secondary" block icon={RotateCcw} onClick={onRetake}>
          {t("retake")}
        </Button>
      </div>
    </div>
  );
}

function Templates({
  level,
  name,
  onPick,
}: {
  level: RiskClass;
  name: string;
  onPick: (narrative: string) => void;
}) {
  const t = useTranslations("review.verdict");
  // Narrowed to one class, so the key is a real message key rather than a template string.
  const tTemplates = useTranslations(`review.templates.${level}`);
  return (
    <div className="flex flex-col gap-2">
      <span className="font-semibold text-text-1">{t("templates")}</span>
      <p className="m-0 text-small text-text-2">{t("templatesHint")}</p>
      <div className="flex flex-wrap gap-2">
        {TEMPLATES.map((which, index) => (
          <Button
            key={which}
            size="sm"
            variant="secondary"
            onClick={() => onPick(tTemplates(which, { name }))}
          >
            {index + 1}
          </Button>
        ))}
      </div>
    </div>
  );
}

/** Debounced autosave. The draft is the doctor's work: losing it is worse than a stale row. */
function useAutosave(
  state: VerdictState,
  draft: ReviewDraft,
  save: ReturnType<typeof useSaveDraft>,
) {
  const [dirty, setDirty] = useState(false);
  const first = useRef(true);
  const body = useMemo(
    () => ({
      confirmed_class: state.confirmedClass,
      narrative: state.narrative,
      narrative_locale: state.narrativeLocale,
      strengths_text: state.strengths || null,
      next_steps: state.steps.filter((step) => step.key || step.text?.trim()),
      clinical_note: state.clinicalNote || null,
    }),
    [state],
  );

  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    setDirty(true);
  }, [body]);

  useEffect(() => {
    if (!dirty || draft.decision) return;
    const timer = setTimeout(() => {
      setDirty(false);
      save.mutate(body);
    }, AUTOSAVE_MS);
    return () => clearTimeout(timer);
    // `save` is a stable mutation object; including it would restart the timer every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dirty, body, draft.decision]);
}

export { Check };
