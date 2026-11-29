"use client";

import {
  FileText,
  Lightbulb,
  MapPin,
  MessageCircleQuestion,
  Send,
  Stethoscope,
  X,
} from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { QueryView } from "@/components/app/query-view";
import { Button, buttonClasses } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useFormatAge } from "@/lib/children/queries";
import { Link } from "@/lib/i18n/navigation";
import { useParentReport } from "@/lib/screening/queries";
import {
  parentReportPath,
  type ParentReport,
  referralPath,
  resultsChatPath,
} from "@/lib/screening/results";

import { DoctorSignature } from "./doctor-signature";
import { ShareSheet } from "./share-sheet";
import {
  DemoNote,
  DoctorFindings,
  DoctorStrengths,
  NextSteps,
  NoScoreNote,
  SectionTitle,
  useVerdictMeaning,
  VerdictHeadline,
} from "./verdict-parts";

/** The parent's result once a panel doctor has signed it (design Results R1-R4, reworked for
 *  SCREENING_SPEC §6.6: a doctor's conclusion, and no number anywhere). */
export function ApprovedResult({ screeningId }: { screeningId: number }) {
  const query = useParentReport(screeningId);
  return <QueryView query={query}>{(report) => <ResultBody report={report} />}</QueryView>;
}

function ResultBody({ report }: { report: ParentReport }) {
  const t = useTranslations("results");
  const format = useFormatter();
  const formatAge = useFormatAge();
  const [sharing, setSharing] = useState(false);
  const name = report.child.name;
  const { meaning, support } = useVerdictMeaning(report.verdict, name);
  const level = report.verdict.confirmed_class;
  // Moderate and above: sharing with a doctor and finding a specialist come first (§6.2).
  const prominent = level !== "low";
  const doctorName = report.signed_by?.signer_name ?? null;

  return (
    <div className="mx-auto flex w-full max-w-(--reading-max) flex-col gap-5">
      <div className="flex items-center gap-1">
        <Link
          href="/home"
          aria-label={t("actions.home")}
          className="-ml-3 flex size-12 items-center justify-center rounded-full text-navy hover:bg-navy-50"
        >
          <X aria-hidden className="size-5.5" />
        </Link>
        <h1 className="m-0 flex-1 text-center font-display text-h3 font-bold text-text-1">
          {t("title", { name })}
        </h1>
        <span className="w-9" />
      </div>

      <DemoNote name={name} isDemo={report.is_demo} />

      <section className="flex flex-col items-center gap-3 rounded-leaf border border-navy-100 bg-(image:--sj-gradient-sky) px-5 pt-5 pb-6 text-center">
        <p className="m-0 text-small text-text-2">
          {t("meta", {
            name,
            age: formatAge(report.age_months),
            date: format.dateTime(new Date(report.finalized_at), { dateStyle: "long" }),
          })}
        </p>
        <VerdictHeadline verdict={report.verdict} />
        {support && (
          <p className="m-0 max-w-[44ch] font-semibold text-pretty text-leaf-ink">{support}</p>
        )}
        <NoScoreNote className="max-w-[44ch]" />
      </section>

      <Card className="flex flex-col gap-3">
        <SectionTitle icon={Lightbulb}>{t("sections.meaning")}</SectionTitle>
        <p className="m-0 leading-[1.7] text-pretty">{meaning}</p>
      </Card>

      <DoctorFindings verdict={report.verdict} doctorName={doctorName} />
      <DoctorStrengths verdict={report.verdict} />
      <NextSteps verdict={report.verdict} name={name} />

      {report.signed_by && <DoctorSignature signedBy={report.signed_by} />}

      <div className="flex flex-col gap-2.5">
        <Button
          size="lg"
          block
          icon={Send}
          variant={prominent ? "primary" : "secondary"}
          onClick={() => setSharing(true)}
        >
          {t("actions.share")}
        </Button>
        {/* Not built in this phase; shown so the parent knows it's coming. */}
        <Soon icon={MapPin} label={t("actions.specialists")} />
        <Link
          href={resultsChatPath(report.screening_id)}
          className={buttonClasses({ variant: "secondary", block: true })}
        >
          <MessageCircleQuestion aria-hidden className="size-5" />
          {t("actions.chat")}
        </Link>
      </div>

      <div className="flex flex-col gap-1 border-t border-border-1 pt-4">
        <Link
          href={parentReportPath(report.screening_id)}
          className={buttonClasses({ variant: "ghost", block: true })}
        >
          <FileText aria-hidden className="size-5" />
          {t("actions.parentReport")}
        </Link>
        {/* The score is clinician-only now, so the parent gets a referral sheet instead of the
            full clinical report — they can still walk into a hospital with something complete. */}
        <Link
          href={referralPath(report.screening_id)}
          className={buttonClasses({ variant: "ghost", block: true })}
        >
          <Stethoscope aria-hidden className="size-5" />
          {t("actions.referral")}
        </Link>
      </div>

      <p className="m-0 text-center text-caption text-text-3">
        {t("reportNo", { no: report.report_no })}
      </p>

      <ShareSheet
        screeningId={report.screening_id}
        childName={name}
        open={sharing}
        onClose={() => setSharing(false)}
      />
    </div>
  );
}

function Soon({ icon: Icon, label }: { icon: typeof MapPin; label: string }) {
  const t = useTranslations("results.actions");
  return (
    <div className="flex min-h-12 items-center justify-center gap-2 rounded-pill border-[1.5px] border-dashed border-border-2 px-5 text-center font-semibold text-text-3">
      <Icon aria-hidden className="size-5" />
      <span>
        {label} · <span className="font-normal">{t("soon")}</span>
      </span>
    </div>
  );
}
