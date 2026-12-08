"use client";

import { ArrowRight, Clock, Smartphone, Trash2, UserRound, Video } from "lucide-react";
import { useTranslations } from "next-intl";
import { useSyncExternalStore } from "react";

import { FormAlert } from "@/components/auth/auth-screen";
import { buttonClasses } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ChoiceCard } from "@/components/ui/choice-card";
import { useErrorMessage } from "@/lib/api/error-message";
import { canRecordClips } from "@/lib/cv/clip-recorder";
import { Link } from "@/lib/i18n/navigation";
import { useSetVideoConsent } from "@/lib/screening/queries";
import { CONSENT_VERSION, type Screening } from "@/lib/screening/rules";

const POINTS = [
  { key: "who", icon: UserRound },
  { key: "when", icon: Clock },
  { key: "data", icon: Smartphone },
  { key: "delete", icon: Trash2 },
] as const;

const noop = () => () => undefined;

/**
 * The optional yes to short videos for the doctor (SCREENING_SPEC §4.10), asked before the
 * games. Off unless the parent ticks it: the consent screen promised picture and sound stay on
 * the phone unless they say so here. Not shown at all when this deployment has no video
 * storage, and explained when the phone can't record.
 */
export function VideoChoice({ screening }: { screening: Screening }) {
  const t = useTranslations("screening.video");
  const errorMessage = useErrorMessage();
  const setConsent = useSetVideoConsent(screening.id);
  // MediaRecorder is a browser question; the server render assumes it can.
  const supported = useSyncExternalStore(noop, canRecordClips, () => true);

  if (!screening.video_available) return null;
  if (!supported && !screening.video_consent) {
    return (
      <Card tone="sky" className="flex gap-2.5 p-3.5 text-[15px] leading-[1.6] text-text-1">
        <Video aria-hidden className="mt-0.5 size-5 shrink-0 text-navy" />
        <span>{t("unsupported")}</span>
      </Card>
    );
  }

  const name = screening.child_name;
  return (
    <Card className="flex flex-col gap-3">
      <div className="flex items-start gap-2.5">
        <Video aria-hidden className="mt-1 size-5 shrink-0 text-teal-ink" />
        <div className="flex flex-col gap-0.5">
          <b className="font-display text-[17px] text-navy">{t("title")}</b>
          <span className="text-small font-semibold text-text-2">{t("optional")}</span>
        </div>
      </div>
      <p className="m-0 leading-[1.7] text-pretty text-text-2">{t("body", { name })}</p>
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        {POINTS.map(({ key, icon: Icon }) => (
          <li key={key} className="flex items-start gap-2.5 text-[15px] leading-[1.6]">
            <Icon aria-hidden className="mt-1 size-4.5 shrink-0 text-teal-ink" />
            <span>{t(`points.${key}`)}</span>
          </li>
        ))}
      </ul>
      {screening.consent_version === CONSENT_VERSION ? (
        <>
          <ChoiceCard
            multi
            name="video-consent"
            value="agree"
            label={t("agree")}
            selected={screening.video_consent}
            onSelect={() => {
              if (!setConsent.isPending) setConsent.mutate(!screening.video_consent);
            }}
          />
          <p className="m-0 text-small text-text-2">{t("changeLater")}</p>
        </>
      ) : (
        // Started under an older consent (version 3: picture and sound never leave the phone).
        // The API refuses a yes until the parent has read the current text (SCREENING_SPEC §2),
        // so the way to video is through that text, not a tick that can only fail.
        <>
          <p className="m-0 text-[15px] leading-[1.6] text-text-1">{t("readConsentFirst")}</p>
          <Link
            href={`/screening/${screening.id}/consent`}
            className={`${buttonClasses({ variant: "secondary" })} self-start`}
          >
            {t("readConsent")}
            <ArrowRight aria-hidden className="size-5" />
          </Link>
        </>
      )}
      {setConsent.isError && <FormAlert message={errorMessage(setConsent.error)} />}
    </Card>
  );
}
