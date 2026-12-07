"use client";

import { RefreshCw, Send, Video } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { FormAlert } from "@/components/auth/auth-screen";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ChoiceCard } from "@/components/ui/choice-card";
import { useErrorMessage } from "@/lib/api/error-message";
import { useRouter } from "@/lib/i18n/navigation";
import {
  type ClipUpload,
  forgetClips,
  retryClip,
  useClipUploads,
} from "@/lib/screening/clip-uploads";
import { useScreening, useSubmitScreening } from "@/lib/screening/queries";
import { pendingPath } from "@/lib/screening/results";
import type { Screening } from "@/lib/screening/rules";

/**
 * `/screening/[id]/submit`: the last parent step (SCREENING_SPEC §8).
 *
 * One thing happens here and nowhere else: the parent authorises a doctor on the Shohojatri
 * panel to read the measurements and the app's draft. The API refuses to submit without that
 * tick, so it is never a silent default — and it is what stands in for an access grant, since a
 * panel reviewer has none (CLAUDE.md §2.5).
 *
 * When the parent said yes to video (§4.10), this is also where the games' clips finish
 * uploading: sending waits for any still on their way, so a doctor never gets half of them.
 */
export function SubmitStep({ screeningId }: { screeningId: number }) {
  const t = useTranslations("screening.submit");
  const errorMessage = useErrorMessage();
  const router = useRouter();
  const submit = useSubmitScreening(screeningId);
  const screening = useScreening(screeningId).data;
  const uploads = useClipUploads(screeningId);
  const sending = uploads.some((u) => u.state === "sending");
  const video = screening?.video_consent ?? false;
  const [consented, setConsented] = useState(false);
  const [showConsentError, setShowConsentError] = useState(false);
  const [showWait, setShowWait] = useState(false);

  const send = () => {
    if (!consented) {
      setShowConsentError(true);
      return;
    }
    if (sending) {
      setShowWait(true);
      return;
    }
    submit.mutate(
      { reviewConsent: true },
      {
        onSuccess: () => {
          forgetClips(screeningId);
          router.replace(pendingPath(screeningId));
        },
      },
    );
  };

  return (
    <div className="mx-auto flex w-full max-w-(--reading-max) flex-col gap-5">
      <header className="flex flex-col gap-2">
        <h1 className="m-0 font-display text-h2 font-bold text-navy">{t("title")}</h1>
        <p className="m-0 leading-[1.7] text-pretty text-text-2">{t("subtitle")}</p>
      </header>

      <Card className="flex flex-col gap-3">
        <b className="font-display text-[17px] text-navy">{t("consentTitle")}</b>
        <p className="m-0 leading-[1.7] text-pretty text-text-2">
          {video ? t("consentBodyVideo") : t("consentBody")}
        </p>
        <ChoiceCard
          name="review-consent"
          value="agree"
          label={t("consentAgree")}
          multi
          selected={consented}
          onSelect={() => {
            setConsented((on) => !on);
            setShowConsentError(false);
          }}
        />
        {showConsentError && !consented && <FormAlert message={t("consentRequired")} />}
      </Card>

      {video && screening && (
        <VideoStatus screening={screening} uploads={uploads} showWait={showWait && sending} />
      )}

      <div className="flex flex-col gap-2.5">
        <Button size="lg" block icon={Send} loading={submit.isPending} onClick={send}>
          {t("submit")}
        </Button>
        {submit.isError && <FormAlert message={errorMessage(submit.error)} />}
      </div>
    </div>
  );
}

/** How the games' videos are doing: arrived (the server's word), still on their way, or failed
 *  in this tab. A failed one can be tried again; sending without it is just pressing Send. */
function VideoStatus({
  screening,
  uploads,
  showWait,
}: {
  screening: Screening;
  uploads: ClipUpload[];
  showWait: boolean;
}) {
  const t = useTranslations("screening.submit.videos");
  const ready = screening.tasks.filter((task) => task.clip).length;
  const sending = uploads.filter((u) => u.state === "sending").length;
  const failed = uploads.filter((u) => u.state === "failed");
  return (
    <Card tone="sky" className="flex flex-col gap-2 text-[15px] leading-[1.6]">
      <b className="flex items-center gap-2 font-display text-[17px] text-navy">
        <Video aria-hidden className="size-5 shrink-0" />
        {t("title")}
      </b>
      <p className="m-0" role="status">
        {sending > 0 ? t("sending", { count: sending }) : t("ready", { count: ready })}
      </p>
      {failed.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-amber-ink">{t("failed", { count: failed.length })}</span>
          <Button
            size="sm"
            variant="secondary"
            icon={RefreshCw}
            onClick={() => failed.forEach((u) => retryClip(screening.id, u.task))}
          >
            {t("retry")}
          </Button>
        </div>
      )}
      {showWait && <FormAlert message={t("wait")} />}
    </Card>
  );
}
