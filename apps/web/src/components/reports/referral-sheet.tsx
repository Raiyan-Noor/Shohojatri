"use client";

import { ClipboardList, FlaskConical, Info, Stethoscope } from "lucide-react";
import { type Locale, useFormatter, useLocale, useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { QueryView } from "@/components/app/query-view";
import { DoctorSignature } from "@/components/results/doctor-signature";
import {
  DoctorStrengths,
  NextSteps,
  VerdictHeadline,
} from "@/components/results/verdict-parts";
import { useFormatAge } from "@/lib/children/queries";
import { useReferralSheet } from "@/lib/screening/queries";
import {
  type ReferralSheet as Sheet,
  resultPath,
  type ScoredTask,
  TASK_GAME,
} from "@/lib/screening/results";

import { DemoStamp, ReportSheet, ReportToolbar, Wordmark } from "./report-frame";

type Loose = (key: string, values?: Record<string, string | number>) => string;

/**
 * `/screenings/[id]/referral`: the parent's printable "take this to your doctor" sheet
 * (SCREENING_SPEC §7, §12).
 *
 * A parent could always print the full clinical report and carry it to an appointment. Making
 * the score clinician-only would have taken that away — a real regression for a parent walking
 * into a government hospital with a piece of paper. This is the replacement: the doctor's
 * verdict, the signature, the answer table and the capture-quality table, and none of the AI's
 * numbers. `ReferralSheetOut` has no field for a score, so that cannot regress.
 */
export function ReferralSheetPage({ screeningId }: { screeningId: number }) {
  const t = useTranslations("report");
  const query = useReferralSheet(screeningId);
  return (
    <QueryView query={query}>
      {(sheet) => (
        <>
          <ReportToolbar back={{ href: resultPath(screeningId), label: t("referral.back") }} />
          <ReferralBody sheet={sheet} />
        </>
      )}
    </QueryView>
  );
}

function ReferralBody({ sheet }: { sheet: Sheet }) {
  const t = useTranslations("report.referral");
  const tClinician = useTranslations("report.clinician");
  const tReport = useTranslations("report");
  const tScreening = useTranslations("screening") as unknown as Loose;
  const tGames = useTranslations("screening.activities.games");
  const format = useFormatter();
  const formatAge = useFormatAge();
  const lang = useLocale() as Locale;
  const name = sheet.child.name;
  const date = format.dateTime(new Date(sheet.finalized_at), { dateStyle: "long" });

  return (
    <ReportSheet lang={lang}>
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b-2 border-navy pb-3">
        <Wordmark lang={lang} />
        <div className="flex flex-col">
          <b className="font-display text-[19px] leading-[1.35] text-navy">
            {t("title", { name })}
          </b>
          <span className="text-caption text-text-2">{t("copy")}</span>
        </div>
        <div className="ml-auto flex flex-col text-right text-small">
          <span className="font-mono font-semibold">{sheet.report_no}</span>
          <span className="text-text-2">{date}</span>
        </div>
      </header>

      {sheet.is_demo && <DemoStamp />}

      <p className="m-0 flex items-start gap-2 rounded-md bg-sky-50 px-4 py-3 text-[15px] leading-[1.6] print:[print-color-adjust:exact]">
        <Info aria-hidden className="mt-0.5 size-4.5 shrink-0 text-navy" />
        {t("intro")}
      </p>

      <dl className="m-0 grid grid-cols-2 gap-x-5 gap-y-2 text-small sm:grid-cols-3 print:grid-cols-3">
        <Fact label={tClinician("ids.child")}>{name}</Fact>
        <Fact label={tClinician("ids.sex")}>
          {tClinician(`sex.${sheet.child.sex ?? "unknown"}` as "sex.unknown")}
        </Fact>
        <Fact label={tClinician("ids.dob")}>
          {format.dateTime(new Date(sheet.child.dob), { dateStyle: "medium", timeZone: "UTC" })}
        </Fact>
        <Fact label={tClinician("ids.age")}>{formatAge(sheet.age_months)}</Fact>
        <Fact label={tClinician("ids.informant")}>
          {tScreening(`details.informants.${sheet.informant}`)}
        </Fact>
        <Fact label={tClinician("ids.version")}>
          <span className="font-mono text-caption">{sheet.questionnaire_version}</span>
        </Fact>
      </dl>

      <section className="grid items-center gap-5 rounded-leaf border border-navy-100 bg-(image:--sj-gradient-sky) px-5 py-4 sm:grid-cols-[220px_1fr] print:grid-cols-[200px_1fr] print:break-inside-avoid">
        <div className="flex flex-col items-center gap-2 text-center">
          <VerdictHeadline verdict={sheet.verdict} />
        </div>
        <div className="flex flex-col gap-1.5">
          <blockquote
            lang={sheet.verdict.narrative_locale}
            className="m-0 border-s-[3px] border-navy-100 ps-4 leading-[1.7] whitespace-pre-line text-pretty"
          >
            {sheet.verdict.narrative}
          </blockquote>
        </div>
      </section>

      <div className="grid gap-5 sm:grid-cols-2 print:grid-cols-2">
        <DoctorStrengths verdict={sheet.verdict} />
        <NextSteps verdict={sheet.verdict} name={name} />
      </div>

      {sheet.signed_by && <DoctorSignature signedBy={sheet.signed_by} />}

      <Section icon={ClipboardList} title={t("answers")}>
        <table className="w-full border-collapse text-small">
          <thead>
            <tr className="border-b border-border-2 text-left">
              <th className="py-1 pe-2 font-semibold">#</th>
              <th className="py-1 pe-2 font-semibold">{tClinician("cols.item")}</th>
              <th className="py-1 pe-2 font-semibold">{tClinician("cols.response")}</th>
            </tr>
          </thead>
          <tbody>
            {sheet.items.map((item) => (
              <tr key={item.item_id} className="border-b border-border-1 align-top">
                <td className="py-1 pe-2 text-caption tabular-nums">
                  {format.number(item.number)}
                  {item.critical ? "*" : ""}
                </td>
                <td className="py-1 pe-2">{lang === "bn" ? item.text_bn : item.text_en}</td>
                <td className="py-1 pe-2">
                  <span className={item.failed ? "font-semibold text-risk-elevated-ink" : ""}>
                    {item.option
                      ? tScreening(`options.${item.type}.${item.option}`)
                      : tClinician("unanswered")}
                  </span>
                  {item.other_text && (
                    <span className="block text-caption text-text-2">
                      “{item.other_text}”
                      {item.mapped_by_ai ? ` · ${tClinician("mappedBy", { ai: "true" })}` : ""}
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>

      <Section icon={Stethoscope} title={t("capture")}>
        <ul className="m-0 flex list-none flex-col gap-1.5 p-0 text-small">
          {sheet.tasks.map((task) => (
            <li key={task.task} className="flex flex-wrap gap-x-3">
              <b>{tGames(TASK_GAME[task.task as ScoredTask] ?? "nameCall")}</b>
              {task.quality?.mean_luma != null && (
                <span className="text-text-2">
                  {tClinician("qualityParts.light", {
                    value: format.number(task.quality.mean_luma, { maximumFractionDigits: 0 }),
                  })}
                </span>
              )}
              {task.quality?.noise_db != null && (
                <span className="text-text-2">
                  {tClinician("qualityParts.noise", {
                    value: format.number(task.quality.noise_db, { maximumFractionDigits: 0 }),
                  })}
                </span>
              )}
              {task.demo && (
                <span className="inline-flex items-center gap-1 text-amber-ink">
                  <FlaskConical aria-hidden className="size-3.5" />
                  {tReport("demo")}
                </span>
              )}
            </li>
          ))}
        </ul>
      </Section>

      {sheet.parent_note && (
        <Section icon={Info} title={tClinician("note")}>
          <p className="m-0 leading-[1.6] whitespace-pre-line">{sheet.parent_note}</p>
        </Section>
      )}

      <Section icon={Info} title={t("method")}>
        <p className="m-0 leading-[1.6]">{t("methodBody")}</p>
        <p className="m-0 text-small text-text-2">{t("noScore")}</p>
      </Section>

      <Section icon={Info} title={t("limitations")}>
        <p className="m-0 text-small leading-[1.6] text-text-2">{tClinician("limits")}</p>
      </Section>

      <footer className="mt-auto flex flex-wrap justify-between gap-x-4 gap-y-1 border-t border-border-1 pt-2 text-caption text-text-3">
        <span>{tReport("footer")}</span>
        <span>{tReport("generated", { date })}</span>
      </footer>
    </ReportSheet>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col">
      <dt className="text-caption text-text-2">{label}</dt>
      <dd className="m-0 font-semibold text-text-1">{children}</dd>
    </div>
  );
}

function Section({
  icon: Icon,
  title,
  children,
}: {
  icon: typeof Info;
  title: string;
  children: ReactNode;
}) {
  return (
    <section className="flex flex-col gap-2 print:break-inside-avoid">
      <h2 className="m-0 flex items-center gap-2 font-display text-[18px] font-bold text-navy print:break-after-avoid">
        <Icon aria-hidden className="size-4.5" />
        {title}
      </h2>
      {children}
    </section>
  );
}
