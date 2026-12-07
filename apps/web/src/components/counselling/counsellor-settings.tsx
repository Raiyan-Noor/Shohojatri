"use client";

import { Plus, Trash2 } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { QueryView } from "@/components/app/query-view";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Chip } from "@/components/ui/chip";
import { IconButton } from "@/components/ui/icon-button";
import { Switch } from "@/components/ui/switch";
import { SelectField, TextField } from "@/components/ui/text-field";
import { ApiRequestError } from "@/lib/api/client";
import { useErrorMessage } from "@/lib/api/error-message";
import {
  type AvailabilityBlock,
  type CounsellorProfile,
  type TimeOff,
  useAvailability,
  useCounsellorProfile,
  useSaveAvailability,
  useSaveCounsellorProfile,
  useSaveTimeOff,
  useTimeOff,
} from "@/lib/counselling/queries";
import { fromBdLocalInput, toBdLocalInput } from "@/lib/dates";
import { Link } from "@/lib/i18n/navigation";

// Saturday first, as a Bangladeshi week runs. Values are Python's weekday(): Monday 0.
const WEEK = [5, 6, 0, 1, 2, 3, 4];
// A Monday, so weekday n is this date plus n days (for the weekday's localised name).
const A_MONDAY = Date.UTC(2026, 11, 7, 6);
const LANGUAGES = ["bn", "en"] as const;

/** `/counselling/settings` (§2): fee, session length, languages, weekly hours and time off. */
export function CounsellorSettings() {
  const t = useTranslations("counselling.settings");
  const profile = useCounsellorProfile();
  const availability = useAvailability();
  const timeOff = useTimeOff();
  return (
    <div className="mx-auto flex w-full max-w-(--reading-max) flex-col gap-6">
      <header className="flex flex-col gap-1">
        <Link href="/counselling" className="text-small font-semibold text-text-link">
          {t("back")}
        </Link>
        <h1 className="m-0 font-display text-h2 font-bold text-navy">{t("title")}</h1>
        <p className="m-0 text-text-2">{t("subtitle")}</p>
      </header>
      <QueryView query={profile}>{(data) => <ProfileForm profile={data} />}</QueryView>
      <QueryView query={availability}>{(data) => <WeeklyHours blocks={data} />}</QueryView>
      <QueryView query={timeOff}>{(data) => <TimeOffList rows={data} />}</QueryView>
    </div>
  );
}

function ProfileForm({ profile }: { profile: CounsellorProfile }) {
  const t = useTranslations("counselling.settings");
  const tLang = useTranslations("counselling.languages");
  const errorMessage = useErrorMessage();
  const save = useSaveCounsellorProfile();
  const [fee, setFee] = useState(String(profile.fee_bdt));
  const [minutes, setMinutes] = useState(profile.session_minutes);
  const [languages, setLanguages] = useState<string[]>(profile.languages);
  const [active, setActive] = useState(profile.active);
  const feeNumber = Number(fee);
  const feeValid = Number.isInteger(feeNumber) && (feeNumber === 0 || feeNumber >= 10);

  return (
    <Card className="flex flex-col gap-4">
      <h2 className="m-0 font-display text-h3 font-bold text-navy">{t("profile")}</h2>
      <TextField
        label={t("fee")}
        hint={t("feeHint")}
        inputMode="numeric"
        value={fee}
        onChange={(event) => setFee(event.target.value.replace(/\D/g, "").slice(0, 6))}
        error={
          fee !== "" && !feeValid
            ? t("feeTooLow")
            : save.isError &&
                save.error instanceof ApiRequestError &&
                save.error.field === "fee_bdt"
              ? errorMessage(save.error)
              : undefined
        }
      />
      <SelectField
        label={t("minutes")}
        value={minutes}
        onChange={(event) => setMinutes(Number(event.target.value))}
      >
        {[20, 30, 45].map((m) => (
          <option key={m} value={m}>
            {t("minutesOption", { minutes: m })}
          </option>
        ))}
      </SelectField>
      <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
        <legend className="mb-1 text-[15px] font-semibold">{t("languages")}</legend>
        <div className="flex gap-2">
          {LANGUAGES.map((l) => (
            <Chip
              key={l}
              label={tLang(l)}
              selected={languages.includes(l)}
              onToggle={() =>
                setLanguages((current) =>
                  current.includes(l) ? current.filter((x) => x !== l) : [...current, l],
                )
              }
            />
          ))}
        </div>
      </fieldset>
      <div className="flex items-center justify-between gap-3">
        <span className="flex flex-col">
          <b>{t("active")}</b>
          <span className="text-small text-text-2">{t("activeHint")}</span>
        </span>
        <Switch checked={active} onChange={setActive} label={t("active")} />
      </div>
      <Button
        loading={save.isPending}
        disabled={!feeValid || fee === "" || languages.length === 0}
        onClick={() =>
          save.mutate({
            fee_bdt: feeNumber,
            session_minutes: minutes as 20 | 30 | 45,
            languages: languages as ("bn" | "en")[],
            active,
          })
        }
      >
        {t("save")}
      </Button>
      {save.isSuccess && <p className="m-0 text-small text-leaf-ink">{t("saved")}</p>}
      {save.isError && !(save.error instanceof ApiRequestError && save.error.field) && (
        <p className="m-0 text-small text-danger">{errorMessage(save.error)}</p>
      )}
    </Card>
  );
}

const hhmm = (value: string) => value.slice(0, 5);

function WeeklyHours({ blocks }: { blocks: AvailabilityBlock[] }) {
  const t = useTranslations("counselling.settings");
  const format = useFormatter();
  const errorMessage = useErrorMessage();
  const save = useSaveAvailability();
  const [rows, setRows] = useState(
    blocks.map((b) => ({ ...b, start: hhmm(b.start), end: hhmm(b.end) })),
  );
  const dayName = (weekday: number) =>
    format.dateTime(new Date(A_MONDAY + weekday * 86_400_000), { weekday: "long" });

  const update = (index: number, patch: Partial<AvailabilityBlock>) =>
    setRows((current) => current.map((row, i) => (i === index ? { ...row, ...patch } : row)));

  return (
    <Card className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 className="m-0 font-display text-h3 font-bold text-navy">{t("hours")}</h2>
        <p className="m-0 text-small text-text-2">{t("hoursHint")}</p>
      </div>
      {WEEK.map((weekday) => {
        const dayRows = rows
          .map((row, index) => ({ row, index }))
          .filter(({ row }) => row.weekday === weekday);
        return (
          <div key={weekday} className="flex flex-col gap-2 border-t border-border-1 pt-3">
            <div className="flex items-center justify-between gap-2">
              <b>{dayName(weekday)}</b>
              <Button
                variant="ghost"
                size="sm"
                icon={Plus}
                onClick={() =>
                  setRows((current) => [...current, { weekday, start: "18:00", end: "20:00" }])
                }
              >
                {t("addHours")}
              </Button>
            </div>
            {dayRows.length === 0 && <span className="text-small text-text-3">{t("closed")}</span>}
            {dayRows.map(({ row, index }) => (
              <div key={index} className="flex items-end gap-2">
                <TextField
                  label={t("from")}
                  type="time"
                  value={row.start}
                  onChange={(event) => update(index, { start: event.target.value })}
                  className="flex-1"
                />
                <TextField
                  label={t("to")}
                  type="time"
                  value={row.end}
                  onChange={(event) => update(index, { end: event.target.value })}
                  className="flex-1"
                />
                <IconButton
                  icon={Trash2}
                  label={t("remove")}
                  onClick={() => setRows((current) => current.filter((_, i) => i !== index))}
                />
              </div>
            ))}
          </div>
        );
      })}
      <Button loading={save.isPending} onClick={() => save.mutate(rows)}>
        {t("saveHours")}
      </Button>
      {save.isSuccess && <p className="m-0 text-small text-leaf-ink">{t("saved")}</p>}
      {save.isError && <p className="m-0 text-small text-danger">{errorMessage(save.error)}</p>}
    </Card>
  );
}

function TimeOffList({ rows: initial }: { rows: TimeOff[] }) {
  const t = useTranslations("counselling.settings");
  const errorMessage = useErrorMessage();
  const save = useSaveTimeOff();
  const [rows, setRows] = useState(
    initial.map((r) => ({ starts: toBdLocalInput(r.starts_at), ends: toBdLocalInput(r.ends_at) })),
  );
  const update = (index: number, patch: Partial<{ starts: string; ends: string }>) =>
    setRows((current) => current.map((row, i) => (i === index ? { ...row, ...patch } : row)));
  const complete = rows.every((r) => r.starts && r.ends && r.ends > r.starts);

  return (
    <Card className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 className="m-0 font-display text-h3 font-bold text-navy">{t("timeOff")}</h2>
        <p className="m-0 text-small text-text-2">{t("timeOffHint")}</p>
      </div>
      {rows.map((row, index) => (
        <div key={index} className="flex flex-wrap items-end gap-2">
          <TextField
            label={t("from")}
            type="datetime-local"
            value={row.starts}
            onChange={(event) => update(index, { starts: event.target.value })}
            className="min-w-48 flex-1"
          />
          <TextField
            label={t("to")}
            type="datetime-local"
            value={row.ends}
            onChange={(event) => update(index, { ends: event.target.value })}
            className="min-w-48 flex-1"
          />
          <IconButton
            icon={Trash2}
            label={t("remove")}
            onClick={() => setRows((current) => current.filter((_, i) => i !== index))}
          />
        </div>
      ))}
      <Button
        variant="secondary"
        icon={Plus}
        onClick={() => setRows((current) => [...current, { starts: "", ends: "" }])}
      >
        {t("addTimeOff")}
      </Button>
      <Button
        loading={save.isPending}
        disabled={!complete}
        onClick={() =>
          save.mutate(
            rows.map((r) => ({
              starts_at: fromBdLocalInput(r.starts),
              ends_at: fromBdLocalInput(r.ends),
            })),
          )
        }
      >
        {t("saveTimeOff")}
      </Button>
      {save.isSuccess && <p className="m-0 text-small text-leaf-ink">{t("saved")}</p>}
      {save.isError && <p className="m-0 text-small text-danger">{errorMessage(save.error)}</p>}
    </Card>
  );
}
