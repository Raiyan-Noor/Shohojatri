"use client";

import { CalendarX, FileText, Flag, Hourglass, MessageSquareText, Video } from "lucide-react";
import { useNow, useTranslations } from "next-intl";
import { useState } from "react";

import { QueryView } from "@/components/app/query-view";
import { OtpInput } from "@/components/auth/otp-input";
import {
  BookingStateChip,
  EmergencyNote,
  FeeLines,
  WhenLine,
  useFormatTime,
  useFormatWhen,
} from "@/components/counselling/parts";
import { SessionBrief } from "@/components/counselling/session-brief";
import { SessionNote } from "@/components/counselling/session-note";
import { Button, buttonClasses } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmSheet } from "@/components/ui/confirm-sheet";
import { Sheet } from "@/components/ui/sheet";
import { TextAreaField } from "@/components/ui/text-field";
import { useErrorMessage } from "@/lib/api/error-message";
import {
  type Booking,
  useBooking,
  useCancelBooking,
  useCorrectOutcome,
  useReportProblem,
  useVerifyCharge,
} from "@/lib/counselling/queries";
import { phaseOf } from "@/lib/counselling/rules";
import { Link } from "@/lib/i18n/navigation";

const OUTCOMES = ["completed", "interrupted", "no_show_parent", "no_show_counsellor"];

/** `/counselling/bookings/[id]`, for whichever side is looking (§3-§9). */
export function BookingDetail({ bookingId }: { bookingId: number }) {
  const booking = useBooking(bookingId);
  return (
    <div className="mx-auto flex w-full max-w-(--reading-max) flex-col gap-5">
      <QueryView query={booking}>{(data) => <Detail booking={data} />}</QueryView>
    </div>
  );
}

function Detail({ booking }: { booking: Booking }) {
  const t = useTranslations("counselling.booking");
  const now = useNow({ updateInterval: 15_000 });
  const phase = phaseOf(booking, now);
  const counsellor = booking.viewer === "counsellor";
  const outcome = OUTCOMES.includes(booking.state);
  const canReport =
    outcome && booking.correctable_until !== null && now < new Date(booking.correctable_until);

  return (
    <>
      <header className="flex flex-col gap-2">
        <Link href="/counselling" className="text-small font-semibold text-text-link">
          {t("back")}
        </Link>
        <h1 className="m-0 font-display text-h2 font-bold text-navy">
          {counsellor
            ? t("titleCounsellor", { child: booking.child.name })
            : t("titleParent", { name: booking.counsellor.name })}
        </h1>
        <div className="flex flex-wrap items-center gap-3">
          <BookingStateChip state={booking.state} />
          <WhenLine booking={booking} />
        </div>
      </header>

      {phase === "paying" && <Paying booking={booking} />}
      {booking.state === "expired" && (
        <Card tone="warm">
          <p className="m-0">{t("expired")}</p>
        </Card>
      )}

      {booking.state === "confirmed" && <JoinCard booking={booking} />}

      <Card className="flex flex-col gap-4">
        {counsellor ? (
          <dl className="m-0 grid gap-1 text-[15px]">
            <dt className="text-text-2">{t("parent")}</dt>
            <dd className="m-0 mb-2">{booking.parent_name}</dd>
            <dt className="text-text-2">{t("child")}</dt>
            <dd className="m-0">
              {t("childAge", { child: booking.child.name, age: booking.child.age_months })}
            </dd>
          </dl>
        ) : (
          <div className="flex flex-col gap-0.5">
            <b className="text-navy">{booking.counsellor.name}</b>
            <span className="text-small text-text-2">
              {[booking.counsellor.specialty, booking.counsellor.organisation]
                .filter(Boolean)
                .join(" · ")}
            </span>
            {booking.counsellor.registration_no && (
              <span className="text-small text-text-2">
                {t("registration", { no: booking.counsellor.registration_no })}
              </span>
            )}
            <span className="mt-2 text-[15px] font-semibold">
              {t("forChild", { child: booking.child.name })}
            </span>
          </div>
        )}
        <div className="flex flex-col gap-1">
          <span className="text-small font-semibold text-text-2">{t("reason")}</span>
          <p className="m-0 whitespace-pre-line">{booking.reason ?? t("noReason")}</p>
        </div>
        {!counsellor && (
          <p className="m-0 flex items-start gap-2 text-small text-text-2">
            <FileText aria-hidden className="mt-0.5 size-4 shrink-0" />
            {booking.share_brief
              ? t("briefShared", { child: booking.child.name, name: booking.counsellor.name })
              : t("briefNotShared", { child: booking.child.name, name: booking.counsellor.name })}
          </p>
        )}
        <FeeLines booking={booking} />
        {!counsellor && booking.fee.left_to_pay > 0 && (
          <p className="m-0 text-small text-text-3">{t("feeNote")}</p>
        )}
        {booking.payment === "waived" && booking.waived_reason && !counsellor && (
          <p className="m-0 text-small text-text-3">{t(`waived.${booking.waived_reason}`)}</p>
        )}
      </Card>

      {counsellor && booking.share_brief && <BriefButton booking={booking} now={now} />}

      {(outcome || phase === "settling" || phase === "joinable") && (
        <SessionNote booking={booking} now={now} />
      )}

      {counsellor && canReport && <Corrections booking={booking} />}
      {canReport && <ReportProblem booking={booking} />}

      {booking.state === "confirmed" && phase === "upcoming" && <CancelButton booking={booking} />}

      <p className="m-0 text-small text-text-3">{t("notRecorded")}</p>
      <EmergencyNote />
    </>
  );
}

/** Held while the ৳10 settles. The OTP can be entered here too, if the parent left the
 *  booking screen before typing it. */
function Paying({ booking }: { booking: Booking }) {
  const t = useTranslations("counselling.booking");
  const tBook = useTranslations("counselling.book");
  const formatTime = useFormatTime();
  const errorMessage = useErrorMessage();
  const verify = useVerifyCharge();
  const [otp, setOtp] = useState("");
  const awaitingOtp = booking.charge?.state === "otp_sent";
  return (
    <Card tone="warm" className="flex flex-col gap-3">
      <p className="m-0 flex items-start gap-2">
        <Hourglass aria-hidden className="mt-0.5 size-5 shrink-0 text-amber-ink" />
        {awaitingOtp ? tBook("otpBody") : t("waitingCharge")}
      </p>
      {booking.hold_expires_at && (
        <p className="m-0 text-small text-text-2">
          {t("heldUntil", { time: formatTime(booking.hold_expires_at) })}
        </p>
      )}
      {awaitingOtp && booking.charge && (
        <>
          <OtpInput
            value={otp}
            onChange={setOtp}
            error={verify.isError ? errorMessage(verify.error) : undefined}
          />
          <Button
            loading={verify.isPending}
            disabled={otp.length < 4}
            onClick={() => booking.charge && verify.mutate({ chargeId: booking.charge.id, otp })}
          >
            {tBook("otpSubmit")}
          </Button>
        </>
      )}
    </Card>
  );
}

function JoinCard({ booking }: { booking: Booking }) {
  const t = useTranslations("counselling.booking");
  const now = useNow({ updateInterval: 15_000 });
  const formatTime = useFormatTime();
  const phase = phaseOf(booking, now);
  if (phase === "settling") {
    return (
      <Card tone="sky">
        <p className="m-0">{t("settling")}</p>
      </Card>
    );
  }
  return (
    <Card tone="calm" className="flex flex-col gap-3">
      {phase === "joinable" ? (
        <Link
          href={`/counselling/bookings/${booking.id}/call`}
          className={buttonClasses({ size: "lg", block: true })}
        >
          <Video aria-hidden className="size-5" />
          {t("join")}
        </Link>
      ) : (
        <p className="m-0 flex items-center gap-2 font-semibold text-teal-deep">
          <Video aria-hidden className="size-5" />
          {t("joinFrom", { time: formatTime(booking.join_opens_at) })}
        </p>
      )}
      <p className="m-0 text-small text-text-2">{t("joinHint")}</p>
    </Card>
  );
}

function CancelButton({ booking }: { booking: Booking }) {
  const t = useTranslations("counselling.booking");
  const formatWhen = useFormatWhen();
  const errorMessage = useErrorMessage();
  const cancel = useCancelBooking(booking.id);
  const [open, setOpen] = useState(false);
  const now = new Date();
  const parent = booking.viewer === "parent";
  const keepsCredit = now < new Date(booking.cancel_free_until);
  const hasCredit = booking.credit_state === "held";

  let body = t("cancelBodyCounsellor");
  if (parent && hasCredit) {
    body = keepsCredit
      ? t("cancelBodyKeep", { until: formatWhen(booking.cancel_free_until) })
      : t("cancelBodyForfeit");
  } else if (parent) {
    body = t("cancelBodyFree");
  }

  return (
    <>
      <Button variant="secondary" icon={CalendarX} onClick={() => setOpen(true)}>
        {t("cancel")}
      </Button>
      {open && (
        <ConfirmSheet
          title={t("cancelTitle")}
          body={body}
          confirmLabel={t("cancelConfirm")}
          cancelLabel={t("keep")}
          danger
          busy={cancel.isPending}
          error={cancel.isError ? errorMessage(cancel.error) : undefined}
          onConfirm={() => cancel.mutate(undefined, { onSuccess: () => setOpen(false) })}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}

function BriefButton({ booking, now }: { booking: Booking; now: Date }) {
  const t = useTranslations("counselling.brief");
  const tCommon = useTranslations("common");
  const [open, setOpen] = useState(false);
  const closes = new Date(new Date(booking.ends_at).getTime() + 24 * 3_600_000);
  if (now >= closes || !["confirmed", ...OUTCOMES].includes(booking.state)) return null;
  return (
    <>
      <Button variant="secondary" icon={FileText} onClick={() => setOpen(true)}>
        {t("open", { child: booking.child.name })}
      </Button>
      <Sheet
        open={open}
        size="wide"
        title={t("title", { child: booking.child.name })}
        closeLabel={tCommon("close")}
        onClose={() => setOpen(false)}
      >
        {open && <SessionBrief bookingId={booking.id} />}
      </Sheet>
    </>
  );
}

/** The counsellor's two corrections (§7.4). */
function Corrections({ booking }: { booking: Booking }) {
  const t = useTranslations("counselling.booking");
  const errorMessage = useErrorMessage();
  const correct = useCorrectOutcome(booking.id);
  const to =
    booking.state === "interrupted"
      ? "completed"
      : booking.state === "no_show_parent"
        ? "interrupted"
        : null;
  if (!to) return null;
  return (
    <Card tone="flat" className="flex flex-col gap-2">
      <p className="m-0 text-[15px]">{t(`correct.${to}Hint`)}</p>
      <Button variant="secondary" loading={correct.isPending} onClick={() => correct.mutate(to)}>
        {t(`correct.${to}`)}
      </Button>
      {correct.isError && (
        <p className="m-0 text-small text-danger">{errorMessage(correct.error)}</p>
      )}
    </Card>
  );
}

function ReportProblem({ booking }: { booking: Booking }) {
  const t = useTranslations("counselling.booking");
  const errorMessage = useErrorMessage();
  const report = useReportProblem(booking.id);
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  return (
    <section className="flex flex-col gap-3">
      {booking.problems.map((problem) => (
        <Card key={problem.at} tone="flat" className="flex items-start gap-2 text-[15px]">
          <MessageSquareText aria-hidden className="mt-0.5 size-5 shrink-0 text-text-3" />
          <span>
            <b className="block text-small text-text-2">{t("reported")}</b>
            {problem.text}
          </span>
        </Card>
      ))}
      {open ? (
        <Card className="flex flex-col gap-3">
          <TextAreaField
            label={t("reportLabel")}
            hint={booking.viewer === "parent" ? t("reportHintParent") : t("reportHintCounsellor")}
            value={text}
            maxLength={1000}
            rows={3}
            onChange={(event) => setText(event.target.value)}
            error={report.isError ? errorMessage(report.error) : undefined}
          />
          <Button
            loading={report.isPending}
            disabled={!text.trim()}
            onClick={() =>
              report.mutate(text.trim(), {
                onSuccess: () => {
                  setText("");
                  setOpen(false);
                },
              })
            }
          >
            {t("reportSend")}
          </Button>
        </Card>
      ) : (
        <Button variant="ghost" icon={Flag} onClick={() => setOpen(true)}>
          {t("report")}
        </Button>
      )}
    </section>
  );
}
