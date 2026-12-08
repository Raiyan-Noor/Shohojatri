"use client";

import { ArrowRight, Compass, Smartphone, Stethoscope, Users } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { QueryView } from "@/components/app/query-view";
import { FormAlert } from "@/components/auth/auth-screen";
import { Button } from "@/components/ui/button";
import { ChoiceCard } from "@/components/ui/choice-card";
import { useErrorMessage } from "@/lib/api/error-message";
import { useRouter } from "@/lib/i18n/navigation";
import { useAcceptConsent, useScreening } from "@/lib/screening/queries";
import { CONSENT_VERSION, resumePath, type Screening } from "@/lib/screening/rules";

import { FlowPage } from "./flow-page";
import { IconTile } from "./icon-tile";

// SCREENING_SPEC §2. Changing any of this text means a new CONSENT_VERSION (lib/screening/rules).
// Exactly four, because the title and `errors.consent_required` both say "four"
// (screening-consent-4, SCREENING_SPEC §2). The third no longer says picture and sound never
// leave the phone: they do if the parent says yes to videos before the games (§4.10).
const POINTS = [
  { key: "notDiagnosis", icon: Compass, tone: "calm" },
  { key: "doctorReviews", icon: Stethoscope, tone: "sky" },
  { key: "onDevice", icon: Smartphone, tone: "warm" },
  { key: "waitForDoctor", icon: Users, tone: "leaf" },
] as const;

/** Step 2: the four consent points. Stored with the text version and time. */
export function ConsentStep({ screeningId }: { screeningId: number }) {
  const screening = useScreening(screeningId);
  return <QueryView query={screening}>{(data) => <ConsentForm screening={data} />}</QueryView>;
}

function ConsentForm({ screening }: { screening: Screening }) {
  const t = useTranslations("screening.consent");
  const errorMessage = useErrorMessage();
  const router = useRouter();
  const accept = useAcceptConsent(screening.id);
  // Agreed to an older text: the box starts empty, so the new one is agreed to on purpose.
  const outdated = screening.consent_at !== null && screening.consent_version !== CONSENT_VERSION;
  const [agreed, setAgreed] = useState(screening.consent_at !== null && !outdated);

  return (
    <FlowPage
      back={{ href: "/home", label: t("home") }}
      step="consent"
      title={t("title")}
      footer={
        <Button
          size="lg"
          block
          iconRight={ArrowRight}
          disabled={!agreed}
          loading={accept.isPending}
          onClick={() =>
            accept.mutate(undefined, {
              // Back from re-reading (the video card sends parents here): to the games.
              onSuccess: (updated) =>
                router.push(
                  outdated && updated.questionnaire_completed_at
                    ? `/screening/${updated.id}/activities`
                    : resumePath(updated),
                ),
            })
          }
        >
          {t("submit")}
        </Button>
      }
    >
      {outdated && (
        <p className="m-0 rounded-md bg-amber-50 p-3 text-[15px] leading-[1.6] text-text-1">
          {t("updated")}
        </p>
      )}
      <ul className="m-0 flex list-none flex-col gap-4 p-0">
        {POINTS.map(({ key, icon, tone }) => (
          <li key={key} className="flex items-start gap-3.5">
            <IconTile icon={icon} tone={tone} />
            <div className="leading-[1.55]">
              <p className="m-0 font-semibold text-text-1">{t(`points.${key}.title`)}</p>
              <p className="m-0 text-[15px] text-text-2">{t(`points.${key}.body`)}</p>
            </div>
          </li>
        ))}
      </ul>
      <ChoiceCard
        multi
        name="consent"
        value="agree"
        label={t("agree")}
        selected={agreed}
        onSelect={() => setAgreed((value) => !value)}
      />
      {/* Stopping after the questions is a real option, not a failure: the doctor reads the answers. */}
      <p className="m-0 text-small leading-[1.6] text-text-2">{t("deviceNote")}</p>
      {accept.isError && <FormAlert message={errorMessage(accept.error)} />}
    </FlowPage>
  );
}
