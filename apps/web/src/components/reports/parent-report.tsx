"use client";

import { Lightbulb, NotebookPen } from "lucide-react";
import { type Locale, useFormatter, useLocale, useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { QueryView } from "@/components/app/query-view";
import { DoctorSignature } from "@/components/results/doctor-signature";
import {
  DemoNote,
  DoctorStrengths,
  NextSteps,
  NoScoreNote,
  useVerdictMeaning,
  VerdictHeadline,
} from "@/components/results/verdict-parts";
import { useMe } from "@/lib/auth/session";
import { useFormatAge } from "@/lib/children/queries";
import { useParentReport } from "@/lib/screening/queries";
import { type ParentReport as Report, resultPath } from "@/lib/screening/results";

import { DemoStamp, ReportSheet, ReportToolbar, Wordmark } from "./report-frame";

/** `/screenings/[id]/report`: the parent's printable report, in the app's language
 *  (SCREENING_SPEC §7, design Parent Report).
 *
 *  It carries the doctor's conclusion, their narrative, the strengths they noted, the next
 *  steps and the signature block. It carries **no score**: `ParentReportOut` has no field for
 *  one, so there is nothing here to leave out by mistake. */
export function ParentReportPage({ screeningId }: { screeningId: number }) {
  const t = useTranslations("report");
  const query = useParentReport(screeningId);
  const isParent = useMe().data?.role === "parent";
  return (
    <QueryView query={query}>
      {(report) => (
        <>
          <ReportToolbar
            back={isParent ? { href: resultPath(screeningId), label: t("back") } : undefined}
          />
          <ParentReport report={report} />
        </>
      )}
    </QueryView>
  );
}

export function ParentReport({ report }: { report: Report }) {
  const t = useTranslations("report");
  const tResults = useTranslations("results");
  const format = useFormatter();
  const formatAge = useFormatAge();
  const lang = useLocale() as Locale;
  const name = report.child.name;
  const { meaning, support } = useVerdictMeaning(report.verdict, name);
  const date = format.dateTime(new Date(report.finalized_at), { dateStyle: "long" });

  return (
    <ReportSheet lang={lang}>
      <header className="flex items-center gap-4 border-b-2 border-navy pb-3">
        <Wordmark lang={lang} />
        <div className="ml-auto flex flex-col text-right">
          <b className="font-display text-[20px] leading-[1.4] text-navy">
            {t("parent.title", { name })}
          </b>
          <span className="text-caption text-text-2">{t("parent.copy")}</span>
        </div>
      </header>

      {report.is_demo && <DemoStamp />}
      <DemoNote name={name} isDemo={false} />

      <dl className="m-0 flex flex-wrap gap-x-6 gap-y-1 text-small text-text-2">
        <Fact label={t("parent.child")}>{name}</Fact>
        <Fact label={t("parent.age")}>{formatAge(report.age_months)}</Fact>
        <Fact label={t("parent.date")}>{date}</Fact>
        <Fact label={t("parent.reportNo")}>{report.report_no}</Fact>
      </dl>

      <section className="grid items-center gap-5 rounded-leaf border border-navy-100 bg-(image:--sj-gradient-sky) px-5 py-4 sm:grid-cols-[220px_1fr] print:grid-cols-[200px_1fr] print:break-inside-avoid">
        <div className="flex flex-col items-center gap-2 text-center">
          <VerdictHeadline verdict={report.verdict} />
        </div>
        <div className="flex flex-col gap-1.5">
          <p className="m-0 text-pretty">{meaning}</p>
          {support && <p className="m-0 font-semibold text-leaf-ink">{support}</p>}
          <NoScoreNote />
        </div>
      </section>

      <ReportSection icon={Lightbulb} title={t("parent.verdict")}>
        <blockquote
          lang={report.verdict.narrative_locale}
          className="m-0 border-s-[3px] border-navy-100 ps-4 leading-[1.75] whitespace-pre-line text-pretty"
        >
          {report.verdict.narrative}
        </blockquote>
      </ReportSection>

      <div className="grid gap-5 sm:grid-cols-[1fr_1fr] print:grid-cols-[1fr_1fr]">
        <DoctorStrengths verdict={report.verdict} />
        <NextSteps verdict={report.verdict} name={name} />
      </div>

      <div className="grid gap-5 sm:grid-cols-[1fr_280px] print:grid-cols-[1fr_280px] print:break-inside-avoid">
        <section className="flex flex-col gap-2">
          <h2 className="m-0 flex items-center gap-2 font-display text-[18px] font-bold text-navy">
            <NotebookPen aria-hidden className="size-4.5" />
            {t("parent.questions")}
          </h2>
          {[1, 2, 3, 4].map((line) => (
            <i key={line} aria-hidden className="block h-7.5 border-b border-border-1" />
          ))}
          <p className="m-0 text-caption leading-[1.55] text-text-3">
            {t("parent.about", { name })}
          </p>
        </section>
        {report.signed_by && <DoctorSignature signedBy={report.signed_by} />}
      </div>

      <footer className="mt-auto flex flex-wrap justify-between gap-x-4 gap-y-1 border-t border-border-1 pt-2 text-caption text-text-3">
        <span>{t("parent.tagline")}</span>
        <span>{t("footer")}</span>
        <span>{t("generated", { date })}</span>
      </footer>
      <span className="sr-only">{tResults("noScore")}</span>
    </ReportSheet>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex gap-1">
      <dt>{label}:</dt>
      <dd className="m-0 font-semibold text-text-1">{children}</dd>
    </div>
  );
}

function ReportSection({
  icon: Icon,
  title,
  children,
}: {
  icon: typeof Lightbulb;
  title: string;
  children: ReactNode;
}) {
  return (
    <section className="flex flex-col gap-2">
      <h2 className="m-0 flex items-center gap-2 font-display text-[18px] font-bold text-navy print:break-after-avoid">
        <Icon aria-hidden className="size-4.5" />
        {title}
      </h2>
      {children}
    </section>
  );
}
