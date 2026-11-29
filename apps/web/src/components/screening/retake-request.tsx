"use client";

import { RotateCcw } from "lucide-react";
import { useTranslations } from "next-intl";

import { QueryView } from "@/components/app/query-view";
import { Button, buttonClasses } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useErrorMessage } from "@/lib/api/error-message";
import { Link, useRouter } from "@/lib/i18n/navigation";
import { usePendingScreening, useScreening, useStartRetake } from "@/lib/screening/queries";
import { type ScoredTask, TASK_GAME } from "@/lib/screening/results";
import { resumePath } from "@/lib/screening/rules";

/** `/screening/[id]/retake`: the doctor could not tell from what was sent (SCREENING_SPEC §8).
 *  The answers are kept; only the flagged activities are done again. */
export function RetakeRequest({ screeningId }: { screeningId: number }) {
  const query = useScreening(screeningId);
  return <QueryView query={query}>{() => <RetakeBody screeningId={screeningId} />}</QueryView>;
}

function RetakeBody({ screeningId }: { screeningId: number }) {
  const t = useTranslations("retake");
  const tGames = useTranslations("screening.activities.games");
  const errorMessage = useErrorMessage();
  const router = useRouter();
  const screening = useScreening(screeningId);
  // The doctor's reason lives on the pending payload, which is readable in this state.
  const pending = usePendingScreening(screeningId).data ?? null;
  const start = useStartRetake(screeningId);

  const tasks = screening.data?.retake_tasks ?? [];

  return (
    <div className="mx-auto flex w-full max-w-(--reading-max) flex-col gap-5">
      <header className="flex flex-col gap-2">
        <h1 className="m-0 font-display text-h2 font-bold text-navy">{t("title")}</h1>
        <p className="m-0 leading-[1.7] text-pretty text-text-2">{t("subtitle")}</p>
      </header>

      {pending?.retake_reason && (
        <Card className="flex flex-col gap-2">
          <b className="font-display text-[17px] text-navy">{t("reasonTitle")}</b>
          <p className="m-0 leading-[1.7] whitespace-pre-line text-pretty">
            {pending.retake_reason}
          </p>
        </Card>
      )}

      <section className="flex flex-col gap-2">
        <b className="font-display text-[17px] text-navy">{t("tasks")}</b>
        <ul className="m-0 flex list-none flex-col gap-2 p-0">
          {tasks.map((task) => (
            <li
              key={task}
              className="rounded-md border border-border-1 px-4 py-3 font-semibold text-text-1"
            >
              {tGames(TASK_GAME[task as ScoredTask] ?? "nameCall")}
            </li>
          ))}
        </ul>
      </section>

      <div className="flex flex-col gap-2.5">
        <Button
          size="lg"
          block
          icon={RotateCcw}
          loading={start.isPending}
          onClick={() =>
            start.mutate(undefined, {
              onSuccess: (updated) => router.replace(resumePath(updated)),
            })
          }
        >
          {t("start")}
        </Button>
        {start.isError && (
          <p role="alert" className="m-0 rounded-md bg-danger-bg px-4 py-3 text-[15px] text-danger">
            {errorMessage(start.error)}
          </p>
        )}
        <Link href="/home" className={buttonClasses({ variant: "ghost", block: true })}>
          {t("later")}
        </Link>
      </div>
    </div>
  );
}
