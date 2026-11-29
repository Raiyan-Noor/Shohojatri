"use client";

import { BadgeCheck, ShieldAlert } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";

import { cx } from "@/lib/cx";
import type { SignedBy } from "@/lib/screening/results";

/**
 * Who signed the report: the reviewing doctor's name, registration number, specialty,
 * organisation and the date.
 *
 * That is the whole signature. There is no cryptography, so the copy says "reviewed and signed
 * by" and never "verified", "certified" or "notarised" — the claim is that a named clinician
 * took responsibility for the conclusion, which is exactly what it is (SCREENING_SPEC §7.5).
 *
 * Shared by the result screen, the parent report, the referral sheet, the share page and the
 * reviewer's own view, so the wording is identical everywhere.
 */
export function DoctorSignature({
  signedBy,
  className,
}: {
  signedBy: SignedBy;
  className?: string;
}) {
  const t = useTranslations("signature");
  const format = useFormatter();
  const withdrawn = signedBy.revoked_at !== null;

  if (withdrawn) {
    return (
      <section
        className={cx(
          "flex items-start gap-2.5 rounded-leaf border border-risk-high-ink/30 bg-risk-high-bg px-4 py-3.5 font-semibold text-risk-high-ink",
          "print:break-inside-avoid print:[print-color-adjust:exact]",
          className,
        )}
      >
        <ShieldAlert aria-hidden className="mt-0.5 size-5 shrink-0" />
        <span>
          {t("withdrawn", {
            name: signedBy.signer_name,
            date: format.dateTime(new Date(signedBy.revoked_at!), { dateStyle: "long" }),
          })}
          {signedBy.revoked_reason && (
            <span className="block font-normal">
              {t("withdrawnReason", { reason: signedBy.revoked_reason })}
            </span>
          )}
        </span>
      </section>
    );
  }

  return (
    <section
      className={cx(
        "flex items-start gap-3 rounded-leaf border border-navy-100 bg-n-50 px-4 py-3.5",
        "print:break-inside-avoid print:[print-color-adjust:exact]",
        className,
      )}
    >
      <span
        aria-hidden
        className="flex size-10 shrink-0 items-center justify-center rounded-full bg-leaf-50 text-leaf"
      >
        <BadgeCheck className="size-6" />
      </span>
      <div className="flex min-w-0 flex-col">
        <span className="text-small text-text-2">{t("title")}</span>
        <b className="font-display text-[17px] leading-[1.4] text-navy">{signedBy.signer_name}</b>
        {signedBy.signer_specialty && (
          <span className="text-small text-text-2">{signedBy.signer_specialty}</span>
        )}
        {signedBy.signer_organisation && (
          <span className="text-small text-text-2">{signedBy.signer_organisation}</span>
        )}
        <span className="text-small text-text-2">
          {t("registrationNo", { no: signedBy.signer_registration_no })}
        </span>
        <span className="text-small text-text-2">
          {t("signedOn", {
            date: format.dateTime(new Date(signedBy.signed_at), { dateStyle: "long" }),
          })}
        </span>
      </div>
    </section>
  );
}
