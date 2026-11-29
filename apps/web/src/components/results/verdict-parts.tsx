"use client";

import { FlaskConical, Footprints, Info, Star, Stethoscope } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { RiskBadge } from "@/components/ui/risk-badge";
import { cx } from "@/lib/cx";
import { isCannedStep, type Verdict } from "@/lib/screening/results";

/**
 * The parent-facing pieces of an approved result: the doctor's level, their narrative, the
 * strengths they noted and the next steps. Shared by the result screen, the parent report, the
 * referral sheet and the share page.
 *
 * None of these touch the AI draft — they only exist for `DoctorVerdict`, which has no score.
 */

type ClassKey = "low" | "moderate" | "elevated" | "high";

export function VerdictHeadline({ verdict }: { verdict: Verdict }) {
  const t = useTranslations("results");
  const level = verdict.confirmed_class as ClassKey;
  return (
    <>
      <RiskBadge level={level} label={t(`classes.${level}`)} size="lg" />
      <h2 className="m-0 font-display text-h2 leading-[1.4] font-bold text-balance text-navy">
        {t(`headline.${level}`)}
      </h2>
    </>
  );
}

export function useVerdictMeaning(verdict: Verdict, name: string) {
  const t = useTranslations("results");
  const level = verdict.confirmed_class as ClassKey;
  return {
    meaning: t(`meaning.${level}`, { name }),
    support: level === "high" ? t("support") : null,
  };
}

/** What the doctor wrote, marked as theirs — the parent should know whose words these are. */
export function DoctorFindings({
  verdict,
  doctorName,
  className,
}: {
  verdict: Verdict;
  doctorName: string | null;
  className?: string;
}) {
  const t = useTranslations("results");
  const tCommon = useTranslations("common.languages");
  const format = useFormatter();
  return (
    <section className={cx("flex flex-col gap-2.5", className)}>
      <h2 className="m-0 flex items-center gap-2 font-display text-[19px] font-bold text-navy">
        <Stethoscope aria-hidden className="size-5" />
        {t("doctorFindings")}
      </h2>
      {doctorName && (
        <p className="m-0 text-small text-text-2">{t("doctorNote", { name: doctorName })}</p>
      )}
      <blockquote
        lang={verdict.narrative_locale}
        className="m-0 border-s-[3px] border-navy-100 ps-4 leading-[1.75] whitespace-pre-line text-pretty text-text-1"
      >
        {verdict.narrative}
      </blockquote>
      <p className="m-0 text-caption text-text-3">
        {t("narrativeLang", { language: tCommon(verdict.narrative_locale) })} ·{" "}
        {t("reviewedOn", {
          date: format.dateTime(new Date(verdict.reviewed_at), { dateStyle: "long" }),
        })}
      </p>
    </section>
  );
}

export function DoctorStrengths({ verdict }: { verdict: Verdict }) {
  const t = useTranslations("results");
  if (!verdict.strengths_text) return null;
  return (
    <section className="flex flex-col gap-2.5">
      <h2 className="m-0 flex items-center gap-2 font-display text-[19px] font-bold text-navy">
        <Star aria-hidden className="size-5" />
        {t("doctorStrengths")}
      </h2>
      <p className="m-0 rounded-lg bg-leaf-50 px-4 py-3 leading-[1.7] whitespace-pre-line text-pretty print:[print-color-adjust:exact]">
        {verdict.strengths_text}
      </p>
    </section>
  );
}

/** The canned steps render in the reader's own language; the doctor's own words as written. */
export function useVerdictSteps(verdict: Verdict, name: string): string[] {
  const t = useTranslations() as unknown as (
    key: string,
    values?: Record<string, string | number>,
  ) => string;
  return verdict.next_steps
    .map((step) => (isCannedStep(step) ? t(step.key, { name }) : (step.text ?? "")))
    .filter(Boolean);
}

export function NextSteps({ verdict, name }: { verdict: Verdict; name: string }) {
  const t = useTranslations("results.sections");
  const format = useFormatter();
  const steps = useVerdictSteps(verdict, name);
  return (
    <section className="flex flex-col gap-3">
      <h2 className="m-0 flex items-center gap-2 font-display text-[19px] font-bold text-navy">
        <Footprints aria-hidden className="size-5" />
        {t("next")}
      </h2>
      <ol className="m-0 flex list-none flex-col gap-2.5 p-0">
        {steps.map((step, index) => (
          <li key={step} className="flex items-start gap-3 leading-[1.6] print:break-inside-avoid">
            <span className="flex size-6.5 shrink-0 items-center justify-center rounded-full bg-navy-50 font-display text-small font-bold text-navy">
              {format.number(index + 1)}
            </span>
            {step}
          </li>
        ))}
      </ol>
    </section>
  );
}

/** "Shohojatri does not give your child a number." Said plainly, once, where it matters. */
export function NoScoreNote({ className }: { className?: string }) {
  const t = useTranslations("results");
  return <p className={cx("m-0 text-small text-text-2", className)}>{t("noScore")}</p>;
}

export function DemoNote({ name, isDemo }: { name: string; isDemo: boolean }) {
  const t = useTranslations("results");
  if (!isDemo) return null;
  return (
    <p className="m-0 flex items-start gap-2.5 rounded-md border border-amber-100 bg-amber-50 px-4 py-3 text-[15px] leading-[1.6] font-semibold text-amber-ink print:[print-color-adjust:exact]">
      <FlaskConical aria-hidden className="mt-0.5 size-5 shrink-0" />
      {t("demoBanner", { name })}
    </p>
  );
}

export function SectionTitle({ icon: Icon, children }: { icon: typeof Info; children: ReactNode }) {
  return (
    <h2 className="m-0 flex items-center gap-2 font-display text-[19px] font-bold text-navy">
      <Icon aria-hidden className="size-5" />
      {children}
    </h2>
  );
}
