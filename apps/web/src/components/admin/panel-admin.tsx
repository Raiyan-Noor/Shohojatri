"use client";

import { Clock, TriangleAlert, Users } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";

import { QueryView } from "@/components/app/query-view";
import { Card } from "@/components/ui/card";
import { usePanelStats } from "@/lib/reviews/queries";
import type { PanelReviewer, PanelStats } from "@/lib/reviews/rules";

/**
 * `/admin/panel` (SCREENING_SPEC §8).
 *
 * Cheap to build and high value in a pitch: it answers "who reads these, and how long does it
 * take?" — the first question a clinician or a partner asks about AI-assisted screening.
 *
 * It also makes the worst failure visible: screenings waiting with nobody on the panel means
 * parents waiting indefinitely.
 */
export function PanelAdmin() {
  const t = useTranslations("admin.panel");
  const query = usePanelStats();
  return (
    <div className="flex w-full flex-col gap-5">
      <header className="flex flex-col gap-1">
        <h1 className="m-0 font-display text-h2 font-bold text-navy">{t("title")}</h1>
        <p className="m-0 text-text-2">{t("subtitle")}</p>
      </header>
      <QueryView query={query}>{(stats) => <PanelBody stats={stats} />}</QueryView>
    </div>
  );
}

function PanelBody({ stats }: { stats: PanelStats }) {
  const t = useTranslations("admin.panel");
  const format = useFormatter();
  const starved = stats.queued > 0 && stats.reviewers.length === 0;

  return (
    <div className="flex flex-col gap-5">
      {starved && (
        <p className="m-0 flex items-start gap-2.5 rounded-md border border-risk-high-ink/30 bg-risk-high-bg px-4 py-3 font-semibold text-risk-high-ink">
          <TriangleAlert aria-hidden className="mt-0.5 size-5 shrink-0" />
          {t("noReviewersWarning")}
        </p>
      )}

      <div className="grid gap-3 sm:grid-cols-3">
        <Stat icon={Clock} label={t("queued")} value={format.number(stats.queued)} />
        <Stat icon={Users} label={t("inReview")} value={format.number(stats.in_review)} />
        <Stat
          icon={Clock}
          label={t("oldestWait")}
          value={
            stats.oldest_wait_days === null
              ? t("oldestWaitNone")
              : t("oldestWaitDays", { days: stats.oldest_wait_days })
          }
        />
      </div>

      <section className="flex flex-col gap-3">
        <h2 className="m-0 font-display text-h3 font-bold text-navy">{t("reviewers")}</h2>
        {stats.reviewers.length === 0 ? (
          <p className="m-0 text-text-2">{t("reviewersEmpty")}</p>
        ) : (
          <ul className="m-0 grid list-none gap-3 p-0 lg:grid-cols-2">
            {stats.reviewers.map((reviewer) => (
              <li key={reviewer.id}>
                <ReviewerCard reviewer={reviewer} />
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

function Stat({ icon: Icon, label, value }: { icon: typeof Clock; label: string; value: string }) {
  return (
    <Card className="flex flex-col gap-1">
      <span className="flex items-center gap-1.5 text-small text-text-2">
        <Icon aria-hidden className="size-4" />
        {label}
      </span>
      <b className="font-display text-h2 text-navy">{value}</b>
    </Card>
  );
}

function ReviewerCard({ reviewer }: { reviewer: PanelReviewer }) {
  const t = useTranslations("admin.panel");
  const format = useFormatter();
  return (
    <Card className="flex flex-col gap-1.5">
      <b className="font-display text-[17px] text-navy">{reviewer.name}</b>
      {reviewer.specialty && <span className="text-small text-text-2">{reviewer.specialty}</span>}
      {reviewer.organisation && (
        <span className="text-small text-text-2">{reviewer.organisation}</span>
      )}
      {reviewer.panel_reviewer_since && (
        <span className="text-small text-text-2">
          {t("panelSince", {
            date: format.dateTime(new Date(reviewer.panel_reviewer_since), {
              dateStyle: "medium",
            }),
          })}
        </span>
      )}
      <span className="flex flex-wrap gap-x-4 text-small text-text-2">
        <span>{t("claimed", { count: reviewer.claimed })}</span>
        <span>{t("approved", { count: reviewer.approved })}</span>
      </span>
    </Card>
  );
}
