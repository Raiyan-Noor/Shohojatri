"use client";

import { Lock, RefreshCw, Video } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { StateView } from "@/components/ui/state-view";
import type { components } from "@/lib/api/schema";
import { useReviewClips } from "@/lib/reviews/queries";
import { TASK_GAME } from "@/lib/screening/results";

type ReviewClip = components["schemas"]["ReviewClip"];
type Chapter = components["schemas"]["ClipChapter"];

/**
 * The games' videos beside the measurements (SCREENING_SPEC §4.10). Each video carries the
 * game's own markers as "jump to" buttons — the calls, the cues, the response windows — so the
 * doctor can see the moment a number was measured from, rather than scrub through two minutes.
 *
 * The URLs are presigned and short-lived; the list refetches before they expire, and a video
 * that won't load offers a reload instead of a broken player.
 */
export function ClipsPanel({ reviewId }: { reviewId: number }) {
  const t = useTranslations("review.clips");
  const query = useReviewClips(reviewId);
  const data = query.data;

  return (
    <section className="flex flex-col gap-3 rounded-lg border border-border-1 p-4">
      <h2 className="m-0 flex items-center gap-2 font-display text-[19px] font-bold text-navy">
        <Video aria-hidden className="size-5 shrink-0" />
        {t("title")}
      </h2>
      {query.isPending ? (
        <StateView kind="loading" />
      ) : !data ? (
        <Reload onClick={() => void query.refetch()} message={t("loadError")} />
      ) : !data.video_consent ? (
        <p className="m-0 text-small text-text-2">{t("none")}</p>
      ) : data.clips.length === 0 ? (
        <p className="m-0 text-small text-text-2">{t("empty")}</p>
      ) : (
        <>
          <p className="m-0 text-small text-text-2">{t("subtitle")}</p>
          <p className="m-0 flex items-start gap-2 text-small text-text-2">
            <Lock aria-hidden className="mt-0.5 size-4 shrink-0 text-teal-deep" />
            {t("privacy")}
          </p>
          {data.clips.map((clip) => (
            <ClipPlayer key={clip.url} clip={clip} onReload={() => void query.refetch()} />
          ))}
        </>
      )}
    </section>
  );
}

function ClipPlayer({ clip, onReload }: { clip: ReviewClip; onReload: () => void }) {
  const t = useTranslations("review.clips");
  const tGames = useTranslations("screening.activities.games");
  const format = useFormatter();
  const video = useRef<HTMLVideoElement>(null);
  const [failed, setFailed] = useState(false);

  const jump = (at: number) => {
    const element = video.current;
    if (!element) return;
    element.currentTime = at;
    void element.play().catch(() => undefined);
  };

  return (
    <article className="flex flex-col gap-2 border-t border-border-1 pt-3 first-of-type:border-t-0">
      <div className="flex items-baseline justify-between gap-2">
        <b className="font-semibold text-text-1">{tGames(TASK_GAME[clip.task])}</b>
        <span className="text-small text-text-2">
          {t("length", { seconds: Math.round(clip.duration_ms / 1000) })}
        </span>
      </div>
      {failed ? (
        <Reload message={t("loadError")} onClick={onReload} />
      ) : (
        // No captions: home audio has no script. The chapters below are the landmarks.
        <video
          ref={video}
          src={clip.url}
          controls
          preload="metadata"
          playsInline
          // Never offered for download: the bucket URL is the doctor's, for this review only.
          controlsList="nodownload"
          onContextMenu={(event) => event.preventDefault()}
          onError={() => setFailed(true)}
          className="aspect-video w-full rounded-md bg-navy-deep"
        />
      )}
      {clip.chapters.length > 0 && !failed && (
        <div className="flex flex-col gap-1.5">
          <span className="text-caption font-semibold text-text-2">{t("chapters")}</span>
          <ul className="m-0 flex list-none flex-wrap gap-1.5 p-0">
            {clip.chapters.map((chapter, index) => (
              <li key={`${chapter.type}-${chapter.at}-${index}`}>
                <button
                  type="button"
                  onClick={() => jump(chapter.at)}
                  className="inline-flex min-h-9 items-center gap-1.5 rounded-pill bg-sky-50 px-3 text-small font-semibold text-navy hover:bg-navy-50 focus-visible:outline-2 focus-visible:outline-blue"
                >
                  <ChapterLabel chapter={chapter} first={isFirstStimulus(clip, index)} />
                  <span className="font-normal text-text-2">
                    {format.number(Math.floor(chapter.at / 60))}:
                    {format.number(Math.floor(chapter.at % 60), { minimumIntegerDigits: 2 })}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </article>
  );
}

function isFirstStimulus(clip: ReviewClip, index: number): boolean {
  return clip.chapters.findIndex((c) => c.type === "stimulus") === index;
}

function ChapterLabel({ chapter, first }: { chapter: Chapter; first: boolean }) {
  const t = useTranslations("review.clips.chapter");
  const tAction = useTranslations("report.clinician.trial.action");
  switch (chapter.type) {
    case "prompt":
    case "cue":
      return <>{t(chapter.type, { trial: chapter.trial ?? 1 })}</>;
    case "response_window":
      return (
        <>
          {chapter.action ? tAction(chapter.action as "clap") : null}
          {chapter.attempt && chapter.attempt > 1 ? " ↻" : null}
        </>
      );
    case "stimulus":
      return <>{first ? t("stimulus") : t("stimulusSwap")}</>;
    case "something_wrong":
      return <>{t("something_wrong")}</>;
  }
}

function Reload({ message, onClick }: { message: string; onClick: () => void }) {
  const t = useTranslations("review.clips");
  return (
    <div className="flex flex-col items-start gap-2">
      <p className="m-0 text-small text-amber-ink">{message}</p>
      <Button size="sm" variant="secondary" icon={RefreshCw} onClick={onClick}>
        {t("refresh")}
      </Button>
    </div>
  );
}
