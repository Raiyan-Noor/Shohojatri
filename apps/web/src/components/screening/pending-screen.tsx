"use client";

import { Clock, Eye } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";

import { QueryView } from "@/components/app/query-view";
import { buttonClasses } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Link } from "@/lib/i18n/navigation";
import { usePendingScreening } from "@/lib/screening/queries";
import { retakePath } from "@/lib/screening/results";

/**
 * `/screening/[id]/submitted`: waiting for the doctor (SCREENING_SPEC §6.6).
 *
 * Review latency is the new product risk, so this screen is deliberately honest: it shows the
 * real queue position, says we cannot promise a time, and never implies a result exists.
 */
export function PendingScreen({ screeningId }: { screeningId: number }) {
  const query = usePendingScreening(screeningId);
  return (
    <QueryView query={query}>
      {(pending) => <PendingBody screeningId={screeningId} pending={pending} />}
    </QueryView>
  );
}

type Pending = NonNullable<ReturnType<typeof usePendingScreening>["data"]>;

function PendingBody({ screeningId, pending }: { screeningId: number; pending: Pending }) {
  const t = useTranslations("pending");
  const format = useFormatter();
  if (pending.retake_tasks.length > 0) {
    return (
      <div className="mx-auto flex w-full max-w-(--reading-max) flex-col gap-4">
        <Card className="flex flex-col items-start gap-3">
          <h1 className="m-0 font-display text-h3 font-bold text-navy">{t("retakeTitle")}</h1>
          <Link href={retakePath(screeningId)} className={buttonClasses({ size: "lg" })}>
            {t("retakeCta")}
          </Link>
        </Card>
      </div>
    );
  }

  return (
    <div className="mx-auto flex w-full max-w-(--reading-max) flex-col gap-5">
      <section className="flex flex-col items-center gap-3 rounded-leaf border border-navy-100 bg-(image:--sj-gradient-sky) px-5 pt-6 pb-7 text-center">
        <span
          aria-hidden
          className="flex size-16 items-center justify-center rounded-full bg-white/70 text-navy"
        >
          {pending.in_review ? <Eye className="size-8" /> : <Clock className="size-8" />}
        </span>
        <h1 className="m-0 font-display text-h2 leading-[1.4] font-bold text-balance text-navy">
          {t("title")}
        </h1>
        <p className="m-0 max-w-[44ch] text-pretty">
          {t("subtitle", { name: pending.child_name })}
        </p>
        <p className="m-0 font-semibold text-teal-deep">
          {pending.in_review
            ? t("inReview")
            : pending.queue_position
              ? t("queuedPosition", { position: pending.queue_position })
              : t("queued")}
        </p>
        {pending.submitted_at && (
          <p className="m-0 text-small text-text-2">
            {t("sentOn", {
              date: format.dateTime(new Date(pending.submitted_at), { dateStyle: "long" }),
            })}
          </p>
        )}
      </section>

      <Card className="flex flex-col gap-2">
        <p className="m-0 leading-[1.7]">{t("wait")}</p>
        <p className="m-0 text-small text-text-2">{t("noSla")}</p>
      </Card>

      <section className="flex flex-col gap-3">
        <h2 className="m-0 font-display text-[19px] font-bold text-navy">{t("whatHappens")}</h2>
        <ol className="m-0 flex list-none flex-col gap-2.5 p-0">
          {(["one", "two", "three"] as const).map((step, index) => (
            <li key={step} className="flex items-start gap-3 leading-[1.6]">
              <span className="flex size-6.5 shrink-0 items-center justify-center rounded-full bg-navy-50 font-display text-small font-bold text-navy">
                {format.number(index + 1)}
              </span>
              {t(`steps.${step}`)}
            </li>
          ))}
        </ol>
      </section>

      <Link href="/home" className={buttonClasses({ variant: "secondary", block: true })}>
        {t("home")}
      </Link>
    </div>
  );
}
