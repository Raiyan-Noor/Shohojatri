"use client";

import { BadgeCheck, NotebookPen, NotebookText } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";

import { Button, buttonClasses } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ChoiceGroup } from "@/components/ui/choice-group";
import { TextAreaField } from "@/components/ui/text-field";
import { useErrorMessage } from "@/lib/api/error-message";
import {
  type Booking,
  type LogVisibility,
  useAddNoteToTimeline,
  useSaveNote,
} from "@/lib/counselling/queries";
import { Link } from "@/lib/i18n/navigation";

const NOTE_MAX = 4000;
const VISIBILITIES: LogVisibility[] = ["care_team", "clinical", "private"];

/** The counsellor's note after the session (§9). Their own words — no AI writes or edits it —
 *  and not part of the child's record until the parent adds it to the timeline. */
export function SessionNote({ booking, now }: { booking: Booking; now: Date }) {
  return booking.viewer === "counsellor" ? (
    <NoteEditor booking={booking} now={now} />
  ) : (
    <NoteForParent booking={booking} />
  );
}

function NoteEditor({ booking, now }: { booking: Booking; now: Date }) {
  const t = useTranslations("counselling.note");
  const format = useFormatter();
  const errorMessage = useErrorMessage();
  const save = useSaveNote(booking.id);
  const note = booking.note;
  const [text, setText] = useState(note?.text ?? "");
  const started = now >= new Date(booking.starts_at);
  const locked =
    note !== null && (note.timeline_log_id !== null || now > new Date(note.editable_until));

  if (!started || booking.state === "no_show_counsellor") return null;
  if (locked && note) {
    return (
      <Card className="flex flex-col gap-2">
        <h2 className="m-0 font-display text-h3 font-bold text-navy">{t("title")}</h2>
        <p className="m-0 whitespace-pre-line">{note.text}</p>
        <p className="m-0 text-small text-text-3">
          {note.timeline_log_id !== null ? t("inRecordCounsellor") : t("locked")}
        </p>
      </Card>
    );
  }
  return (
    <Card className="flex flex-col gap-3">
      <h2 className="m-0 flex items-center gap-2 font-display text-h3 font-bold text-navy">
        <NotebookPen aria-hidden className="size-5" />
        {t("title")}
      </h2>
      <TextAreaField
        label={t("label")}
        hint={t("hint", { child: booking.child.name })}
        value={text}
        maxLength={NOTE_MAX}
        rows={7}
        onChange={(event) => setText(event.target.value)}
        error={save.isError ? errorMessage(save.error) : undefined}
      />
      <div className="flex flex-wrap items-center gap-3">
        <Button loading={save.isPending} disabled={!text.trim()} onClick={() => save.mutate(text)}>
          {note ? t("update") : t("save")}
        </Button>
        {note && (
          <span className="text-small text-text-3">
            {t("editableUntil", {
              date: format.dateTime(new Date(note.editable_until), { dateStyle: "medium" }),
            })}
          </span>
        )}
      </div>
    </Card>
  );
}

function NoteForParent({ booking }: { booking: Booking }) {
  const t = useTranslations("counselling.note");
  const tVisibility = useTranslations("logs.visibility");
  const format = useFormatter();
  const errorMessage = useErrorMessage();
  const add = useAddNoteToTimeline(booking.id);
  const [visibility, setVisibility] = useState<LogVisibility>("care_team");
  const note = booking.note;

  if (!note) {
    return (
      <Card tone="flat">
        <p className="m-0 text-text-2">{t("notYet")}</p>
      </Card>
    );
  }
  return (
    <Card className="flex flex-col gap-4">
      <h2 className="m-0 flex items-center gap-2 font-display text-h3 font-bold text-navy">
        <NotebookText aria-hidden className="size-5" />
        {t("titleParent")}
      </h2>
      <p className="m-0 whitespace-pre-line leading-[1.7]">{note.text}</p>
      <p className="m-0 flex items-start gap-2 text-small text-text-2">
        <BadgeCheck aria-hidden className="mt-0.5 size-4 shrink-0 text-leaf-ink" />
        <span>
          {[note.author_name, note.author_specialty, note.author_organisation]
            .filter(Boolean)
            .join(" · ")}
          {note.author_registration_no && (
            <span className="block">{t("registration", { no: note.author_registration_no })}</span>
          )}
          <span className="block">
            {format.dateTime(new Date(note.updated_at), { dateStyle: "medium" })}
          </span>
        </span>
      </p>

      {note.timeline_log_id !== null && booking.child.id !== null ? (
        <Link
          href={`/children/${booking.child.id}/timeline#log-${note.timeline_log_id}`}
          className={buttonClasses({ variant: "secondary" })}
        >
          {t("inRecord", { child: booking.child.name })}
        </Link>
      ) : (
        <div className="flex flex-col gap-3 rounded-md bg-n-50 p-4">
          <p className="m-0 text-[15px]">{t("notInRecord", { child: booking.child.name })}</p>
          <b id={`note-visibility-${booking.id}`} className="text-[15px]">
            {t("whoSees")}
          </b>
          <ChoiceGroup
            name={`note-visibility-${booking.id}`}
            labelledBy={`note-visibility-${booking.id}`}
            value={visibility}
            onChange={(value) => setVisibility(value as LogVisibility)}
            options={VISIBILITIES.map((v) => ({
              value: v,
              label: tVisibility(`${v}.label`),
              description: tVisibility(`${v}.hint`),
            }))}
          />
          <Button loading={add.isPending} onClick={() => add.mutate(visibility)}>
            {t("add", { child: booking.child.name })}
          </Button>
          {add.isError && <p className="m-0 text-small text-danger">{errorMessage(add.error)}</p>}
        </div>
      )}
    </Card>
  );
}
