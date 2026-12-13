"use client";

import { FileText, Info, RotateCcw, Send, Sparkles } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { type FormEvent, useEffect, useRef, useState } from "react";

import { ChatMarkdown } from "@/components/chat/chat-markdown";
import { QueryView } from "@/components/app/query-view";
import { SessionBrief } from "@/components/counselling/session-brief";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { IconButton } from "@/components/ui/icon-button";
import { Tabs } from "@/components/ui/tabs";
import { useErrorMessage } from "@/lib/api/error-message";
import { askSessionBrief, useBriefConversation } from "@/lib/counselling/brief-chat";
import { type Booking, useSessionBrief } from "@/lib/counselling/queries";
import { briefReadable } from "@/lib/counselling/rules";
import { cx } from "@/lib/cx";

type Tab = "summary" | "ai";
const SUGGESTIONS = ["summary", "strengths", "questions", "home"] as const;
const MAX_LENGTH = 1000;
// Replies may use the companion's small Markdown subset; the brief has no entries to cite.
const noCitations = () => null;

/**
 * The counsellor's side panel (COUNSELLING_SPEC §6, §6.1): the brief the parent shared, and
 * Shohojatri AI over that brief and nothing else. On the session page and beside the call.
 */
export function CounsellorPanel({ booking, now }: { booking: Booking; now: Date }) {
  const t = useTranslations("counselling.panel");
  const child = booking.child.name;

  if (!booking.share_brief) {
    if (booking.state !== "confirmed") return null;
    return (
      <Card tone="flat" className="flex items-start gap-2 text-[15px]">
        <FileText aria-hidden className="mt-0.5 size-5 shrink-0 text-text-3" />
        <span>{t("notShared", { child })}</span>
      </Card>
    );
  }
  if (!briefReadable(booking, now)) return null;
  return <Panel booking={booking} />;
}

function Panel({ booking }: { booking: Booking }) {
  const t = useTranslations("counselling.panel");
  const brief = useSessionBrief(booking.id, true);
  const [tab, setTab] = useState<Tab>("summary");
  const child = booking.child.name;
  const idPrefix = `brief-${booking.id}`;

  return (
    <Card className="flex flex-col gap-4">
      <h2 className="m-0 font-display text-h3 font-bold text-navy">{t("title", { child })}</h2>
      <Tabs
        items={[
          { id: "summary", label: t("tabs.summary"), icon: FileText },
          { id: "ai", label: t("tabs.ai"), icon: Sparkles },
        ]}
        value={tab}
        onChange={setTab}
        label={t("tabsLabel", { child })}
        idPrefix={idPrefix}
      />
      <QueryView query={brief}>
        {(data) => (
          // Both stay mounted, so switching tabs never drops a reply that is streaming in.
          <>
            <div
              role="tabpanel"
              id={`${idPrefix}-panel-summary`}
              aria-labelledby={`${idPrefix}-tab-summary`}
              hidden={tab !== "summary"}
            >
              <SessionBrief brief={data} />
            </div>
            <div
              role="tabpanel"
              id={`${idPrefix}-panel-ai`}
              aria-labelledby={`${idPrefix}-tab-ai`}
              hidden={tab !== "ai"}
            >
              {data.ai_available ? (
                <BriefAssistant bookingId={booking.id} child={child} />
              ) : (
                <p className="m-0 text-[15px] text-text-2">{t("ai.unavailable")}</p>
              )}
            </div>
          </>
        )}
      </QueryView>
    </Card>
  );
}

type Pending = { question: string; reply: string };

function BriefAssistant({ bookingId, child }: { bookingId: number; child: string }) {
  const t = useTranslations("counselling.panel.ai");
  const locale = useLocale() === "en" ? "en" : "bn";
  const errorMessage = useErrorMessage();
  const { turns, append } = useBriefConversation(bookingId);
  const [draft, setDraft] = useState("");
  const [pending, setPending] = useState<Pending | null>(null);
  const [failed, setFailed] = useState<{ question: string; error: unknown } | null>(null);
  const abort = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const busy = pending !== null;
  const inputId = `brief-ai-${bookingId}`;

  // Leaving stops the reply; an unfinished answer is dropped, never half-kept.
  useEffect(() => () => abort.current?.abort(), []);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [turns.length, pending?.reply, failed]);

  async function ask(question: string) {
    const message = question.trim();
    if (!message || busy) return;
    setFailed(null);
    setDraft("");
    setPending({ question: message, reply: "" });
    const controller = new AbortController();
    abort.current = controller;
    let reply = "";
    try {
      await askSessionBrief(
        bookingId,
        { message, locale, history: turns },
        (piece) => {
          reply += piece;
          setPending((p) => p && { ...p, reply });
        },
        controller.signal,
      );
      append({ role: "user", content: message }, { role: "assistant", content: reply.trim() });
    } catch (error) {
      if (controller.signal.aborted) return;
      setFailed({ question: message, error });
      setDraft(message);
    } finally {
      if (!controller.signal.aborted) setPending(null);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void ask(draft);
  }

  return (
    <div className="flex flex-col gap-3">
      <p className="m-0 flex items-start gap-2 rounded-[16px] bg-sky-50 px-3.5 py-2.5 text-small leading-[1.6] font-medium text-blue-ink">
        <Info aria-hidden className="mt-0.5 size-4.5 shrink-0" />
        {t("banner")}
      </p>

      <div aria-live="polite" className="flex flex-col gap-3">
        {turns.length === 0 && !pending && (
          <Bubble from="assistant">{t("intro", { child })}</Bubble>
        )}
        {turns.map((turn, index) => (
          <Bubble key={index} from={turn.role}>
            {turn.content}
          </Bubble>
        ))}
        {pending && (
          <>
            <Bubble from="user">{pending.question}</Bubble>
            {pending.reply ? (
              <Bubble from="assistant">{pending.reply}</Bubble>
            ) : (
              <p role="status" className="m-0 flex items-center gap-2 text-small text-text-2">
                <Sparkles
                  aria-hidden
                  className="size-4 animate-[sj-breathe_1.4s_var(--ease-in-out)_infinite] text-teal motion-reduce:animate-none"
                />
                {t("thinking")}
              </p>
            )}
          </>
        )}
        {failed && (
          <div
            role="alert"
            className="flex flex-col items-start gap-2 rounded-[16px] bg-amber-50 px-4 py-3 text-[15px] leading-[1.6] text-text-1"
          >
            {errorMessage(failed.error)}
            <Button
              size="sm"
              variant="secondary"
              icon={RotateCcw}
              onClick={() => void ask(failed.question)}
            >
              {t("retry")}
            </Button>
          </div>
        )}
        <div ref={end} />
      </div>

      <div className="flex flex-wrap gap-2">
        {SUGGESTIONS.map((key) => (
          <button
            key={key}
            type="button"
            disabled={busy}
            onClick={() => void ask(t(`suggestions.${key}`, { child }))}
            className={cx(
              "min-h-10 cursor-pointer rounded-pill border-[1.5px] border-border-2 bg-white px-3.5 text-small font-semibold text-text-2",
              "enabled:hover:border-navy enabled:hover:text-navy disabled:cursor-not-allowed disabled:opacity-45",
            )}
          >
            {t(`suggestions.${key}`, { child })}
          </button>
        ))}
      </div>

      <form onSubmit={submit} className="flex items-center gap-1.5">
        <label htmlFor={inputId} className="sr-only">
          {t("inputLabel")}
        </label>
        <input
          id={inputId}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          maxLength={MAX_LENGTH}
          placeholder={t("placeholder", { child })}
          autoComplete="off"
          enterKeyHint="send"
          className="min-h-12 min-w-0 flex-1 rounded-pill border border-border-1 bg-surface-sunken px-4 text-body text-text-1 placeholder:text-n-400 focus-visible:border-blue"
        />
        <IconButton
          type="submit"
          icon={Send}
          label={t("send")}
          variant="soft"
          disabled={busy || !draft.trim()}
        />
      </form>
    </div>
  );
}

function Bubble({ from, children }: { from: "user" | "assistant"; children: string }) {
  const me = from === "user";
  return (
    <div
      className={cx(
        "max-w-[92%] px-4 py-2.5 text-[15px] leading-[1.65]",
        me
          ? "self-end rounded-leaf-r bg-navy whitespace-pre-line text-white"
          : "self-start rounded-leaf border border-border-1 bg-white text-text-1 shadow-xs",
      )}
    >
      {me ? children : <ChatMarkdown text={children} cite={noCitations} />}
    </div>
  );
}
