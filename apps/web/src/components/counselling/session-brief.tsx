"use client";

import { useLocale, useTranslations } from "next-intl";

import { QueryView } from "@/components/app/query-view";
import { DoctorSignature } from "@/components/results/doctor-signature";
import { RiskBadge } from "@/components/ui/risk-badge";
import { useSessionBrief } from "@/lib/counselling/queries";

/** What the parent chose to share (§6): a snapshot from when the session was booked. The
 *  doctor-signed screening result is the reviewer's class and words — never the AI draft. */
export function SessionBrief({ bookingId }: { bookingId: number }) {
  const t = useTranslations("counselling.brief");
  const tResults = useTranslations("results");
  const locale = useLocale();
  const brief = useSessionBrief(bookingId, true);
  return (
    <QueryView query={brief}>
      {(data) => (
        <div className="flex flex-col gap-5 text-[15px] leading-[1.6]">
          <p className="m-0 text-small text-text-3">{t("snapshot")}</p>
          <section className="flex flex-col gap-1">
            <h3 className="m-0 font-display text-h3 text-navy">
              {t("child", { child: data.child.name, age: data.child.age_months })}
            </h3>
            <p className="m-0">
              <b>{t("diagnosis")}</b> {data.diagnosis ?? t("none")}
            </p>
          </section>

          {data.screening && (
            <section className="flex flex-col gap-2">
              <h3 className="m-0 font-display text-h3 text-navy">{t("screening")}</h3>
              <RiskBadge
                level={data.screening.confirmed_class}
                label={tResults(`classes.${data.screening.confirmed_class}`)}
              />
              {data.screening.narrative && (
                <p className="m-0 whitespace-pre-line">{data.screening.narrative}</p>
              )}
              {data.screening.strengths_text && (
                <p className="m-0">
                  <b>{t("strengths")}</b> {data.screening.strengths_text}
                </p>
              )}
              <DoctorSignature
                signedBy={{
                  signer_name: data.screening.signer_name,
                  signer_registration_no: data.screening.signer_registration_no,
                  signer_specialty: data.screening.signer_specialty ?? null,
                  signer_organisation: data.screening.signer_organisation ?? null,
                  signed_at: data.screening.signed_at,
                  revoked_at: null,
                  revoked_reason: null,
                }}
              />
            </section>
          )}

          <section className="flex flex-col gap-2">
            <h3 className="m-0 font-display text-h3 text-navy">{t("profile")}</h3>
            {data.characteristics.length === 0 ? (
              <p className="m-0 text-text-2">{t("none")}</p>
            ) : (
              data.characteristics.map((section) => (
                <div key={section.id} className="flex flex-col gap-0.5">
                  <b>{locale === "en" ? section.title_en : section.title_bn}</b>
                  <ul className="m-0 pl-5">
                    {section.answers.map((answer) => (
                      <li key={answer}>{answer}</li>
                    ))}
                  </ul>
                </div>
              ))
            )}
          </section>

          <section className="flex flex-col gap-1">
            <h3 className="m-0 font-display text-h3 text-navy">{t("goals")}</h3>
            {data.goals.length === 0 ? (
              <p className="m-0 text-text-2">{t("none")}</p>
            ) : (
              <ul className="m-0 pl-5">
                {data.goals.map((goal) => (
                  <li key={goal.title}>{goal.title}</li>
                ))}
              </ul>
            )}
          </section>
        </div>
      )}
    </QueryView>
  );
}
