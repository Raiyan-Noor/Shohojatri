"use client";

import { ArrowLeft, ArrowRight, FileText, ShieldCheck, Smartphone } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { QueryView } from "@/components/app/query-view";
import { OtpInput } from "@/components/auth/otp-input";
import { ConsentPoints, EmergencyNote, useFormatTime } from "@/components/counselling/parts";
import { SmsConnect } from "@/components/parent/sms-connect";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Chip } from "@/components/ui/chip";
import { StateView } from "@/components/ui/state-view";
import { Stepper } from "@/components/ui/stepper";
import { Switch } from "@/components/ui/switch";
import { SelectField, TextAreaField } from "@/components/ui/text-field";
import { ApiRequestError } from "@/lib/api/client";
import { useErrorMessage } from "@/lib/api/error-message";
import { useMe } from "@/lib/auth/session";
import { useChildren } from "@/lib/children/queries";
import {
  type BookingTerms,
  type CounsellorCard,
  useCounsellors,
  useCreateBooking,
  useSlots,
  useTerms,
  useVerifyCharge,
} from "@/lib/counselling/queries";
import { slotsByDay } from "@/lib/counselling/rules";
import { useRouter } from "@/lib/i18n/navigation";

type Step = "slot" | "details" | "consent" | "pay";
const STEPS: Step[] = ["slot", "details", "consent", "pay"];
const REASON_MAX = 1000;

/** `/counselling/book/[counsellorId]` (§3.2): slot → what it's about → consent and price →
 *  the ৳10 OTP. Everything the parent agrees to is on screen before any code is sent. */
export function BookingFlow({ counsellorId }: { counsellorId: number }) {
  const counsellors = useCounsellors();
  return (
    <div className="mx-auto flex w-full max-w-(--reading-max) flex-col gap-5">
      <QueryView query={counsellors}>
        {(list) => {
          const counsellor = list.find((c) => c.id === counsellorId);
          return counsellor ? <Flow counsellor={counsellor} /> : <NotBookable />;
        }}
      </QueryView>
    </div>
  );
}

function NotBookable() {
  const t = useTranslations("counselling.book");
  return <StateView kind="empty" title={t("notBookableTitle")} message={t("notBookable")} />;
}

function Flow({ counsellor }: { counsellor: CounsellorCard }) {
  const t = useTranslations("counselling.book");
  const router = useRouter();
  const errorMessage = useErrorMessage();
  const terms = useTerms(counsellor.id);
  const slots = useSlots(counsellor.id);
  const children = useChildren();
  const create = useCreateBooking();
  const me = useMe().data;

  const [step, setStep] = useState<Step>("slot");
  const [slot, setSlot] = useState<string | null>(null);
  const [childId, setChildId] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const [shareBrief, setShareBrief] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [charge, setCharge] = useState<{ chargeId: number; bookingId: number } | null>(null);

  const kids = children.data ?? [];
  const chosenChild = childId ?? (kids.length === 1 ? kids[0].id : null);
  const childName = kids.find((c) => c.id === chosenChild)?.name ?? "";

  const submit = (current: BookingTerms) => {
    if (!slot || chosenChild === null) return;
    setNotice(null);
    create.mutate(
      {
        counsellor_id: counsellor.id,
        child_id: chosenChild,
        starts_at: slot,
        reason: reason.trim() || null,
        share_brief: shareBrief,
        fee_shown: current.fee_bdt,
        amount_shown: current.amount,
        consent: true,
      },
      {
        onSuccess: (created) => {
          // A number subscribed to our SMS service is charged at once, with no code to type:
          // then the booking page waits for Banglalink's confirmation instead.
          if (created.charge?.state === "otp_sent") {
            setCharge({ chargeId: created.charge.id, bookingId: created.booking.id });
            setStep("pay");
          } else {
            router.push(`/counselling/bookings/${created.booking.id}`);
          }
        },
        onError: (error) => {
          const code = error instanceof ApiRequestError ? error.code : null;
          if (code === "slot_unavailable") {
            void slots.refetch();
            setSlot(null);
            setStep("slot");
          }
          if (code === "caas_amount_changed" || code === "counselling_fee_changed") {
            void terms.refetch();
          }
          setNotice(errorMessage(error));
        },
      },
    );
  };

  return (
    <>
      <header className="flex flex-col gap-1">
        <h1 className="m-0 font-display text-h2 font-bold text-navy">
          {t("title", { name: counsellor.name })}
        </h1>
        <Stepper
          steps={STEPS.map((s) => t(`steps.${s}`))}
          current={STEPS.indexOf(step)}
          countLabel={t("stepCount", { current: STEPS.indexOf(step) + 1, total: STEPS.length })}
        />
      </header>

      {notice && (
        <p role="alert" className="m-0 rounded-md bg-amber-50 px-4 py-3 text-amber-ink">
          {notice}
        </p>
      )}

      {step === "slot" && (
        <QueryView
          query={slots}
          empty={<StateView kind="empty" message={t("noSlots")} />}
          isEmpty={(data) => data.slots.length === 0}
        >
          {(data) => (
            <SlotPicker
              slots={data.slots}
              value={slot}
              onChange={setSlot}
              onNext={() => setStep("details")}
            />
          )}
        </QueryView>
      )}

      {step === "details" && (
        <Card className="flex flex-col gap-5">
          {kids.length > 1 && (
            <SelectField
              label={t("child")}
              value={chosenChild ?? ""}
              onChange={(event) => setChildId(Number(event.target.value) || null)}
            >
              <option value="">{t("childPick")}</option>
              {kids.map((child) => (
                <option key={child.id} value={child.id}>
                  {child.name}
                </option>
              ))}
            </SelectField>
          )}
          <TextAreaField
            label={t("reason")}
            optionalLabel={t("optional")}
            hint={t("reasonHint", { name: counsellor.name })}
            value={reason}
            maxLength={REASON_MAX}
            rows={4}
            onChange={(event) => setReason(event.target.value)}
          />
          <div className="flex items-start gap-3 rounded-md bg-n-50 p-4">
            <FileText aria-hidden className="mt-0.5 size-5 shrink-0 text-navy" />
            <div className="flex flex-1 flex-col gap-1">
              <b>{t("shareBrief", { child: childName || t("yourChild") })}</b>
              <span className="text-small text-text-2">
                {t("shareBriefBody", { name: counsellor.name })}
              </span>
            </div>
            <Switch checked={shareBrief} onChange={setShareBrief} label={t("shareBriefLabel")} />
          </div>
          <Nav
            onBack={() => setStep("slot")}
            onNext={() => setStep("consent")}
            nextDisabled={chosenChild === null}
          />
        </Card>
      )}

      {step === "consent" && (
        <QueryView query={terms}>
          {(current) => (
            <Card className="flex flex-col gap-5">
              <div className="flex items-center gap-2 font-display text-h3 font-bold text-navy">
                <ShieldCheck aria-hidden className="size-6" />
                {t("consentTitle")}
              </div>
              <ConsentPoints
                doctorName={counsellor.name}
                registrationNo={counsellor.registration_no}
              />
              <PriceBox terms={current} />
              <EmergencyNote />
              {/* The ৳10 reaches AppLink only through the id connecting gives us. */}
              {current.payment === "charge" && me && !me.sms_connected && <SmsConnect compact />}
              <Nav
                onBack={() => setStep("details")}
                onNext={() => submit(current)}
                nextLabel={current.payment === "charge" ? t("payAndBook") : t("agreeAndBook")}
                nextDisabled={current.payment === "charge" && !me?.sms_connected}
                busy={create.isPending}
              />
            </Card>
          )}
        </QueryView>
      )}

      {step === "pay" && charge && (
        <PayStep
          chargeId={charge.chargeId}
          onDone={() => router.push(`/counselling/bookings/${charge.bookingId}`)}
        />
      )}
    </>
  );
}

function SlotPicker({
  slots,
  value,
  onChange,
  onNext,
}: {
  slots: string[];
  value: string | null;
  onChange: (slot: string) => void;
  onNext: () => void;
}) {
  const t = useTranslations("counselling.book");
  const format = useFormatter();
  const formatTime = useFormatTime();
  const days = slotsByDay(slots);
  const [day, setDay] = useState(days[0]?.day ?? "");
  const shown = days.find((d) => d.day === day) ?? days[0];

  return (
    <Card className="flex flex-col gap-5">
      <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
        <legend className="mb-2 font-semibold">{t("pickDay")}</legend>
        <div className="flex flex-wrap gap-2">
          {days.map((d) => (
            <Chip
              key={d.day}
              label={format.dateTime(new Date(`${d.day}T12:00:00+06:00`), {
                weekday: "short",
                day: "numeric",
                month: "short",
              })}
              selected={d.day === shown?.day}
              onToggle={() => setDay(d.day)}
            />
          ))}
        </div>
      </fieldset>
      {shown && (
        <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
          <legend className="mb-2 font-semibold">{t("pickTime")}</legend>
          <div className="flex flex-wrap gap-2">
            {shown.slots.map((s) => (
              <Chip
                key={s}
                label={formatTime(s)}
                selected={s === value}
                onToggle={() => onChange(s)}
              />
            ))}
          </div>
          <p className="m-0 text-small text-text-3">{t("bdTime")}</p>
        </fieldset>
      )}
      <Button block iconRight={ArrowRight} disabled={!value} onClick={onNext}>
        {t("next")}
      </Button>
    </Card>
  );
}

/** What is paid now and what is left (§5), before any OTP. */
function PriceBox({ terms }: { terms: BookingTerms }) {
  const t = useTranslations("counselling.book");
  const tFee = useTranslations("counselling.fee");
  const lines: string[] = [];
  if (terms.payment === "charge") lines.push(t("priceCharge"));
  if (terms.payment === "credit") lines.push(t("priceCredit"));
  if (terms.payment === "waived") lines.push(t(`waived.${terms.waived_reason ?? "caas_off"}`));
  if (terms.fee_bdt > 0) {
    lines.push(
      t("priceLeft", { fee: terms.fee_bdt, paid: terms.paid_at_booking, left: terms.left_to_pay }),
    );
  }
  if (terms.payment !== "waived") {
    lines.push(t("cancelRules", { hours: terms.cancel_free_hours }));
  }
  return (
    <div className="flex flex-col gap-2 rounded-md border border-border-1 bg-n-25 p-4">
      <b className="font-display text-h3 text-navy">
        {terms.payment === "charge"
          ? t("payNow", { amount: 10 })
          : terms.fee_bdt === 0
            ? tFee("free")
            : t("payNowNothing")}
      </b>
      {lines.map((line) => (
        <p key={line} className="m-0 text-[15px] leading-[1.6]">
          {line}
        </p>
      ))}
    </div>
  );
}

/** The ৳10 OTP. A wrong code is retried on the same charge; nothing here starts a new one. */
function PayStep({ chargeId, onDone }: { chargeId: number; onDone: () => void }) {
  const t = useTranslations("counselling.book");
  const errorMessage = useErrorMessage();
  const verify = useVerifyCharge();
  const [otp, setOtp] = useState("");
  return (
    <Card className="flex flex-col gap-4">
      <div className="flex items-start gap-3">
        <Smartphone aria-hidden className="mt-0.5 size-6 shrink-0 text-navy" />
        <div className="flex flex-col gap-1">
          <b className="font-display text-h3 text-navy">{t("otpTitle")}</b>
          <p className="m-0 text-text-2">{t("otpBody")}</p>
        </div>
      </div>
      <OtpInput
        value={otp}
        onChange={setOtp}
        error={verify.isError ? errorMessage(verify.error) : undefined}
      />
      <Button
        block
        loading={verify.isPending}
        disabled={otp.length < 4}
        onClick={() => verify.mutate({ chargeId, otp }, { onSuccess: onDone })}
      >
        {t("otpSubmit")}
      </Button>
      <p className="m-0 text-small text-text-3">{t("otpHold")}</p>
    </Card>
  );
}

function Nav({
  onBack,
  onNext,
  nextLabel,
  nextDisabled = false,
  busy = false,
}: {
  onBack: () => void;
  onNext: () => void;
  nextLabel?: string;
  nextDisabled?: boolean;
  busy?: boolean;
}) {
  const t = useTranslations("counselling.book");
  return (
    <div className="flex flex-wrap gap-3">
      <Button variant="secondary" icon={ArrowLeft} onClick={onBack}>
        {t("back")}
      </Button>
      <Button className="flex-1" disabled={nextDisabled} loading={busy} onClick={onNext}>
        {nextLabel ?? t("next")}
      </Button>
    </div>
  );
}
