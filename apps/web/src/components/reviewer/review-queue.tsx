"use client";

import { Clock, FlaskConical } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";

import { QueryView } from "@/components/app/query-view";
import { Button, buttonClasses } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { StateView } from "@/components/ui/state-view";
import { useErrorMessage } from "@/lib/api/error-message";
import { useFormatAge } from "@/lib/children/queries";
import { Link, useRouter } from "@/lib/i18n/navigation";
import { useClaimReview, useMyReviews, useReviewQueue } from "@/lib/reviews/queries";
import {
  myReviewsPath,
  type QueueItem,
  reviewPath,
  reviewsPath,
  urgencyOf,
} from "@/lib/reviews/rules";

/**
 * `/reviews`: the shared queue, oldest first (SCREENING_SPEC §8).
 *
 * An unclaimed row shows **queue metadata only** — no child name and no AI class. Showing the
 * class would let reviewers cherry-pick the easy cases, and it is child data: a reviewer has no
 * relationship to this child until they claim the review.
 */
export function ReviewQueue() {
  const t = useTranslations("review");
  const query = useReviewQueue();
  return (
    <div className="flex w-full flex-col gap-5">
      <header className="flex flex-wrap items-start gap-3">
        <div className="flex flex-1 flex-col gap-1">
          <h1 className="m-0 font-display text-h2 font-bold text-navy">{t("queueTitle")}</h1>
          <p className="m-0 text-text-2">{t("queueSubtitle")}</p>
        </div>
        <Link href={myReviewsPath} className={buttonClasses({ variant: "secondary" })}>
          {t("openMine")}
        </Link>
      </header>
      <QueryView query={query}>
        {(rows) =>
          rows.length === 0 ? (
            <StateView kind="empty" title={t("queueEmpty")} message={t("queueEmptyHint")} />
          ) : (
            <ul className="m-0 grid list-none gap-3 p-0 lg:grid-cols-2">
              {rows.map((row) => (
                <QueueRow key={row.id} row={row} />
              ))}
            </ul>
          )
        }
      </QueryView>
    </div>
  );
}

/** `/reviews/mine`: what this reviewer has claimed or decided. */
export function MyReviews() {
  const t = useTranslations("review");
  const query = useMyReviews();
  return (
    <div className="flex w-full flex-col gap-5">
      <header className="flex flex-wrap items-start gap-3">
        <h1 className="m-0 flex-1 font-display text-h2 font-bold text-navy">{t("mineTitle")}</h1>
        <Link href={reviewsPath} className={buttonClasses({ variant: "secondary" })}>
          {t("backToQueue")}
        </Link>
      </header>
      <QueryView query={query}>
        {(rows) =>
          rows.length === 0 ? (
            <StateView kind="empty" title={t("mineEmpty")} />
          ) : (
            <ul className="m-0 grid list-none gap-3 p-0 lg:grid-cols-2">
              {rows.map((row) => (
                <li key={row.id}>
                  <Link href={reviewPath(row.id)} className="block no-underline">
                    <Card className="flex flex-col gap-2 hover:border-navy-100">
                      <QueueFacts row={row} />
                    </Card>
                  </Link>
                </li>
              ))}
            </ul>
          )
        }
      </QueryView>
    </div>
  );
}

function QueueRow({ row }: { row: QueueItem }) {
  const t = useTranslations("review");
  const errorMessage = useErrorMessage();
  const router = useRouter();
  const claim = useClaimReview();

  return (
    <li>
      <Card className="flex flex-col gap-3">
        <QueueFacts row={row} />
        {row.claimed ? (
          <p className="m-0 text-small text-text-2">{t("claimedByOther")}</p>
        ) : (
          <Button
            block
            loading={claim.isPending}
            onClick={() =>
              claim.mutate(row.id, { onSuccess: (draft) => router.push(reviewPath(draft.id)) })
            }
          >
            {t("claim")}
          </Button>
        )}
        {claim.isError && (
          <p role="alert" className="m-0 rounded-md bg-danger-bg px-4 py-3 text-[15px] text-danger">
            {errorMessage(claim.error)}
          </p>
        )}
      </Card>
    </li>
  );
}

/** Everything an unclaimed row may show: age, locale, how long it has waited, how much there
 *  is to look at. Deliberately no name and no class. */
function QueueFacts({ row }: { row: QueueItem }) {
  const t = useTranslations("review");
  const format = useFormatter();
  const formatAge = useFormatAge();
  const urgency = urgencyOf(row.waiting_days);

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <span
          className={
            urgency === "overdue"
              ? "rounded-pill bg-risk-elevated-bg px-2.5 py-0.5 text-caption font-bold text-risk-elevated-ink"
              : "rounded-pill bg-navy-50 px-2.5 py-0.5 text-caption font-bold text-navy"
          }
        >
          {t(`urgency.${urgency}`)}
        </span>
        {row.attempt > 1 && (
          <span className="rounded-pill bg-n-100 px-2.5 py-0.5 text-caption font-semibold text-text-2">
            {t("attempt", { n: row.attempt })}
          </span>
        )}
        {row.is_demo && (
          <span className="inline-flex items-center gap-1 rounded-pill bg-amber-50 px-2.5 py-0.5 text-caption font-bold text-amber-ink">
            <FlaskConical aria-hidden className="size-3.5" />
            {t("demo")}
          </span>
        )}
        <span className="ms-auto font-mono text-caption text-text-3">#{row.id}</span>
      </div>

      <div className="flex flex-col gap-0.5">
        <b className="font-display text-[17px] text-text-1">
          {t("age", { age: formatAge(row.age_months) })}
        </b>
        <span className="flex items-center gap-1.5 text-small text-text-2">
          <Clock aria-hidden className="size-4" />
          {t(`waiting.${urgency}`, { days: row.waiting_days })} ·{" "}
          {format.dateTime(new Date(row.submitted_at), { dateStyle: "medium" })}
        </span>
      </div>

      <div className="flex flex-wrap gap-x-4 gap-y-1 text-small text-text-2">
        <span>{t("activities", { count: row.tasks })}</span>
        <span className="uppercase">{row.locale}</span>
      </div>
    </>
  );
}
