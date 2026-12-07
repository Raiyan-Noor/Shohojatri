"use client";

import {
  CalendarCheck,
  CalendarClock,
  CalendarX,
  CircleCheck,
  CircleSlash,
  Hourglass,
  PhoneMissed,
  Siren,
  WifiOff,
  type LucideIcon,
} from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";

import { useClientConfig } from "@/lib/app/client-config";
import type { Booking } from "@/lib/counselling/queries";
import { cx } from "@/lib/cx";

type State = Booking["state"];

const STATE_LOOK: Record<State, { icon: LucideIcon; className: string }> = {
  held: { icon: Hourglass, className: "bg-amber-50 text-amber-ink" },
  confirmed: { icon: CalendarCheck, className: "bg-teal-50 text-teal-deep" },
  completed: { icon: CircleCheck, className: "bg-sprout-50 text-leaf-ink" },
  cancelled_by_parent: { icon: CalendarX, className: "bg-n-100 text-text-2" },
  cancelled_by_counsellor: { icon: CalendarX, className: "bg-n-100 text-text-2" },
  no_show_parent: { icon: PhoneMissed, className: "bg-n-100 text-text-2" },
  no_show_counsellor: { icon: PhoneMissed, className: "bg-n-100 text-text-2" },
  interrupted: { icon: WifiOff, className: "bg-amber-50 text-amber-ink" },
  expired: { icon: CircleSlash, className: "bg-n-100 text-text-2" },
};

/** A booking's state as a chip: icon and words, never colour alone. */
export function BookingStateChip({ state }: { state: State }) {
  const t = useTranslations("counselling.states");
  const { icon: Icon, className } = STATE_LOOK[state];
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1.5 rounded-pill px-3 py-1 text-small font-semibold",
        className,
      )}
    >
      <Icon aria-hidden className="size-4" />
      {t(state)}
    </span>
  );
}

/** "সোম, ৮ ডিসে · সন্ধ্যা ৬:০০", in Bangladesh time (the app's fixed zone). */
export function useFormatWhen(): (iso: string) => string {
  const format = useFormatter();
  return (iso) =>
    format.dateTime(new Date(iso), {
      weekday: "short",
      day: "numeric",
      month: "short",
      hour: "numeric",
      minute: "2-digit",
    });
}

export function useFormatTime(): (iso: string) => string {
  const format = useFormatter();
  return (iso) => format.dateTime(new Date(iso), { hour: "numeric", minute: "2-digit" });
}

export function WhenLine({ booking }: { booking: Booking }) {
  const formatWhen = useFormatWhen();
  const t = useTranslations("counselling.booking");
  const minutes = Math.round(
    (new Date(booking.ends_at).getTime() - new Date(booking.starts_at).getTime()) / 60_000,
  );
  return (
    <span className="inline-flex items-center gap-1.5 font-semibold text-text-1">
      <CalendarClock aria-hidden className="size-5 text-navy" />
      {t("when", { when: formatWhen(booking.starts_at), minutes })}
    </span>
  );
}

/** "Doctor's fee ৳500 · paid at booking ৳10 · pay the doctor ৳490" (§5), as rows. */
export function FeeLines({ booking }: { booking: Booking }) {
  const t = useTranslations("counselling.fee");
  const { fee } = booking;
  const counsellor = booking.viewer === "counsellor";
  if (fee.fee_bdt === 0) {
    return <p className="m-0 font-semibold text-leaf-ink">{t("free")}</p>;
  }
  return (
    <dl className="m-0 grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 text-[15px]">
      <dt className="text-text-2">{t("fee")}</dt>
      <dd className="m-0 text-right">{t("amount", { amount: fee.fee_bdt })}</dd>
      <dt className="text-text-2">{t("paidAtBooking")}</dt>
      <dd className="m-0 text-right">{t("amount", { amount: fee.paid_at_booking })}</dd>
      <dt className="font-bold text-text-1">{counsellor ? t("collect") : t("leftToPay")}</dt>
      <dd className="m-0 text-right font-bold text-navy">
        {t("amount", { amount: fee.left_to_pay })}
      </dd>
    </dl>
  );
}

/** The 999 line, on the booking and call screens (§1). */
export function EmergencyNote({ className }: { className?: string }) {
  const t = useTranslations("counselling");
  return (
    <p
      className={cx(
        "m-0 flex items-start gap-2 rounded-md bg-risk-high-bg px-4 py-3 text-small text-risk-high-ink",
        className,
      )}
    >
      <Siren aria-hidden className="mt-0.5 size-4 shrink-0" />
      {t("emergency")}
    </p>
  );
}

/** The consent points shown before any OTP (§8), in plain words. The 999 line sits beside
 *  them as `EmergencyNote`, so it isn't repeated here. */
export function ConsentPoints({
  doctorName,
  registrationNo,
}: {
  doctorName: string;
  registrationNo: string | null;
}) {
  const t = useTranslations("counselling.consent");
  const region = useClientConfig().data?.counselling_region ?? null;
  return (
    <ul className="m-0 flex list-disc flex-col gap-2 pl-5 text-[15px] leading-[1.6] text-text-1">
      <li>{t("doctor", { name: doctorName, registration: registrationNo ?? "—" })}</li>
      <li>{t("notRecorded")}</li>
      <li>{region ? t("travelsRegion", { region }) : t("travels")}</li>
      <li>{t("camera")}</li>
    </ul>
  );
}
