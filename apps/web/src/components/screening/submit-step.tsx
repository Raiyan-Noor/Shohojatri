"use client";

import { Send } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { FormAlert } from "@/components/auth/auth-screen";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ChoiceCard } from "@/components/ui/choice-card";
import { useErrorMessage } from "@/lib/api/error-message";
import { useRouter } from "@/lib/i18n/navigation";
import { useSubmitScreening } from "@/lib/screening/queries";
import { pendingPath } from "@/lib/screening/results";

/**
 * `/screening/[id]/submit`: the last parent step (SCREENING_SPEC §8).
 *
 * One thing happens here and nowhere else: the parent authorises a doctor on the Shohojatri
 * panel to read the measurements and the app's draft. The API refuses to submit without that
 * tick, so it is never a silent default — and it is what stands in for an access grant, since a
 * panel reviewer has none (CLAUDE.md §2.5).
 */
export function SubmitStep({ screeningId }: { screeningId: number }) {
  const t = useTranslations("screening.submit");
  const errorMessage = useErrorMessage();
  const router = useRouter();
  const submit = useSubmitScreening(screeningId);
  const [consented, setConsented] = useState(false);
  const [showConsentError, setShowConsentError] = useState(false);

  const send = () => {
    if (!consented) {
      setShowConsentError(true);
      return;
    }
    submit.mutate(
      { reviewConsent: true },
      { onSuccess: () => router.replace(pendingPath(screeningId)) },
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
        <p className="m-0 leading-[1.7] text-pretty text-text-2">{t("consentBody")}</p>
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

      <div className="flex flex-col gap-2.5">
        <Button size="lg" block icon={Send} loading={submit.isPending} onClick={send}>
          {t("submit")}
        </Button>
        {submit.isError && <FormAlert message={errorMessage(submit.error)} />}
      </div>
    </div>
  );
}
