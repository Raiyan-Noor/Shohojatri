"use client";

import { ArrowRight, BadgeCheck, Languages, Settings, Ticket, Video } from "lucide-react";
import { useFormatter, useNow, useTranslations } from "next-intl";

import { QueryView } from "@/components/app/query-view";
import {
  BookingStateChip,
  EmergencyNote,
  useFormatTime,
  useFormatWhen,
} from "@/components/counselling/parts";
import { buttonClasses } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { StateView } from "@/components/ui/state-view";
import { useMe } from "@/lib/auth/session";
import {
  type Booking,
  type CounsellorCard,
  useBookings,
  useCounsellors,
  useCredits,
} from "@/lib/counselling/queries";
import { phaseOf, sortBookings } from "@/lib/counselling/rules";
import { cx } from "@/lib/cx";
import { Link } from "@/lib/i18n/navigation";

/** `/counselling`: a parent's doctors and sessions, or a counsellor's sessions (§3, §5). */
export function CounsellingHome() {
  const me = useMe().data;
  if (!me) return null;
  return me.role === "parent" ? <ParentHome /> : <CounsellorHome />;
}

function ParentHome() {
  const t = useTranslations("counselling.home");
  const counsellors = useCounsellors();
  const bookings = useBookings();
  const credits = useCredits();
  const available = credits.data?.filter((c) => c.state === "available").length ?? 0;

  return (
    <div className="mx-auto flex w-full max-w-(--reading-max) flex-col gap-6">
      <header className="flex flex-col gap-1.5">
        <h1 className="m-0 font-display text-h1 font-bold text-navy">{t("parentTitle")}</h1>
        <p className="m-0 text-text-2">{t("parentSubtitle")}</p>
      </header>

      {available > 0 && (
        <Card tone="warm" className="flex items-start gap-3">
          <Ticket aria-hidden className="mt-0.5 size-5 shrink-0 text-amber-ink" />
          <p className="m-0">{t("credits", { count: available })}</p>
        </Card>
      )}

      <section aria-labelledby="sessions-title" className="flex flex-col gap-3">
        <h2 id="sessions-title" className="m-0 font-display text-h3 font-bold text-text-1">
          {t("mine")}
        </h2>
        <QueryView query={bookings} empty={<p className="m-0 text-text-2">{t("noBookings")}</p>}>
          {(list) => <BookingList bookings={list} />}
        </QueryView>
      </section>

      <section aria-labelledby="doctors-title" className="flex flex-col gap-3">
        <h2 id="doctors-title" className="m-0 font-display text-h3 font-bold text-text-1">
          {t("doctors")}
        </h2>
        <QueryView
          query={counsellors}
          empty={<StateView kind="empty" title={t("noDoctorsTitle")} message={t("noDoctors")} />}
        >
          {(list) => (
            <ul className="m-0 grid list-none gap-4 p-0">
              {list.map((counsellor) => (
                <li key={counsellor.id}>
                  <CounsellorTile counsellor={counsellor} />
                </li>
              ))}
            </ul>
          )}
        </QueryView>
      </section>

      <EmergencyNote />
    </div>
  );
}

function CounsellorTile({ counsellor }: { counsellor: CounsellorCard }) {
  const t = useTranslations("counselling.card");
  const tLang = useTranslations("counselling.languages");
  const tFee = useTranslations("counselling.fee");
  const formatWhen = useFormatWhen();
  return (
    <Card className="flex flex-col gap-3">
      <div className="flex flex-col gap-0.5">
        <b className="font-display text-[19px] text-navy">{counsellor.name}</b>
        {counsellor.specialty && <span className="text-text-2">{counsellor.specialty}</span>}
        {counsellor.organisation && (
          <span className="text-small text-text-2">{counsellor.organisation}</span>
        )}
        {counsellor.registration_no && (
          <span className="inline-flex items-center gap-1 text-small text-text-2">
            <BadgeCheck aria-hidden className="size-4 text-leaf-ink" />
            {t("registration", { no: counsellor.registration_no })}
          </span>
        )}
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-[15px]">
        <span className="font-semibold text-text-1">
          {counsellor.fee_bdt === 0
            ? tFee("free")
            : t("fee", { fee: counsellor.fee_bdt, minutes: counsellor.session_minutes })}
        </span>
        <span className="inline-flex items-center gap-1 text-text-2">
          <Languages aria-hidden className="size-4" />
          {counsellor.languages.map((l) => tLang(l)).join(" · ")}
        </span>
      </div>
      {counsellor.fee_bdt > 0 && <p className="m-0 text-small text-text-2">{t("payDoctor")}</p>}
      <div className="flex flex-col gap-1">
        <span className="text-small font-semibold text-text-2">{t("nextSlots")}</span>
        {counsellor.next_slots.length === 0 ? (
          <span className="text-small text-text-3">{t("noSlots")}</span>
        ) : (
          <span className="text-[15px] text-text-1">
            {counsellor.next_slots.map(formatWhen).join(" · ")}
          </span>
        )}
      </div>
      <Link
        href={`/counselling/book/${counsellor.id}`}
        aria-disabled={counsellor.next_slots.length === 0}
        className={cx(
          buttonClasses({ block: true }),
          counsellor.next_slots.length === 0 && "pointer-events-none opacity-45",
        )}
      >
        {t("book")}
      </Link>
    </Card>
  );
}

function CounsellorHome() {
  const t = useTranslations("counselling.home");
  const bookings = useBookings();
  return (
    <div className="flex w-full flex-col gap-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h1 className="m-0 font-display text-h1 font-bold text-navy">{t("counsellorTitle")}</h1>
          <p className="m-0 text-text-2">{t("counsellorSubtitle")}</p>
        </div>
        <Link href="/counselling/settings" className={buttonClasses({ variant: "secondary" })}>
          <Settings aria-hidden className="size-5" />
          {t("settings")}
        </Link>
      </header>
      <QueryView query={bookings} empty={<p className="m-0 text-text-2">{t("noBookings")}</p>}>
        {(list) => <BookingList bookings={list} />}
      </QueryView>
    </div>
  );
}

/** Sessions, live ones first. Each row says what to do next: join, pay, or nothing. */
export function BookingList({ bookings }: { bookings: Booking[] }) {
  const now = useNow({ updateInterval: 30_000 });
  return (
    <ul className="m-0 grid list-none gap-3 p-0 lg:grid-cols-2">
      {sortBookings(bookings, now).map((booking) => (
        <li key={booking.id}>
          <BookingRow booking={booking} now={now} />
        </li>
      ))}
    </ul>
  );
}

function BookingRow({ booking, now }: { booking: Booking; now: Date }) {
  const t = useTranslations("counselling.booking");
  const tFee = useTranslations("counselling.fee");
  const format = useFormatter();
  const formatWhen = useFormatWhen();
  const formatTime = useFormatTime();
  const counsellor = booking.viewer === "counsellor";
  const phase = phaseOf(booking, now);
  const other = counsellor
    ? t("aboutChild", { child: booking.child.name, age: booking.child.age_months })
    : // A parent may have more than one child, so say which one the session is about.
      `${booking.counsellor.name} · ${booking.child.name}`;

  return (
    <Link
      href={`/counselling/bookings/${booking.id}`}
      className="flex flex-col gap-2 rounded-lg border border-border-1 bg-white p-4 text-text-1 no-underline shadow-sm hover:border-navy"
    >
      <span className="flex flex-wrap items-center justify-between gap-2">
        <b className="text-[17px]">{formatWhen(booking.starts_at)}</b>
        <BookingStateChip state={booking.state} />
      </span>
      <span className="text-text-2">{other}</span>
      {counsellor && booking.state === "confirmed" && booking.fee.left_to_pay > 0 && (
        <span className="text-small font-semibold text-navy">
          {tFee("collectShort", { amount: booking.fee.left_to_pay })}
        </span>
      )}
      {phase === "joinable" && (
        <span className="inline-flex items-center gap-1.5 font-semibold text-teal-deep">
          <Video aria-hidden className="size-5" />
          {t("joinNow")}
          <ArrowRight aria-hidden className="size-4" />
        </span>
      )}
      {phase === "upcoming" && (
        <span className="text-small text-text-3">
          {t("opensAt", {
            time: formatTime(booking.join_opens_at),
            relative: format.relativeTime(new Date(booking.starts_at), now),
          })}
        </span>
      )}
    </Link>
  );
}
