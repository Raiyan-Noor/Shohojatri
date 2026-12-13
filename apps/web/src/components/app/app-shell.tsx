"use client";

import { ClipboardList, LogOut, MessagesSquare, Settings, Users } from "lucide-react";
import Image from "next/image";
import { useLocale, useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { NotificationBell } from "@/components/notifications/notification-bell";
import { Button } from "@/components/ui/button";
import { LanguageToggle } from "@/components/ui/language-toggle";
import { homePathFor, isPanelReviewer, useLogout, useMe } from "@/lib/auth/session";
import { useCounsellingAvailable } from "@/lib/counselling/queries";
import { useReviewQueue } from "@/lib/reviews/queries";
import { cx } from "@/lib/cx";
import { Link } from "@/lib/i18n/navigation";

const WORDMARKS = {
  bn: { src: "/brand/wordmark_bn.png", width: 96 },
  en: { src: "/brand/wordmark_en.png", width: 143 },
} as const;

/** The reviewer's way back to the queue, with how many screenings are waiting. */
function ReviewsLink() {
  const t = useTranslations("review");
  const queue = useReviewQueue();
  const waiting = queue.data?.filter((row) => !row.claimed).length ?? 0;
  return (
    <Link
      href="/reviews"
      className="inline-flex min-h-12 shrink-0 items-center gap-1.5 rounded-pill px-3 font-semibold text-navy hover:bg-navy-50"
    >
      <ClipboardList aria-hidden className="size-5" />
      <span className="max-sm:sr-only">{t("nav")}</span>
      {waiting > 0 && (
        <span className="inline-flex min-w-5.5 items-center justify-center rounded-pill bg-navy px-1.5 text-caption font-bold text-white">
          {waiting}
        </span>
      )}
    </Link>
  );
}

/** A reviewer logs in to the queue, so the way to their children (and to asking a parent for
 *  access to one) has to be in the header, not only behind a URL. */
function ChildrenLink() {
  const t = useTranslations("review");
  return (
    <Link
      href="/specialist"
      className="inline-flex min-h-12 shrink-0 items-center gap-1.5 rounded-pill px-3 font-semibold text-navy hover:bg-navy-50"
    >
      <Users aria-hidden className="size-5" />
      <span className="max-sm:sr-only">{t("navChildren")}</span>
    </Link>
  );
}

/** A counsellor's way to their sessions (COUNSELLING_SPEC §2), while calls are switched on. */
function SessionsLink() {
  const t = useTranslations("counselling");
  if (!useCounsellingAvailable()) return null;
  return (
    <Link
      href="/counselling"
      className="inline-flex min-h-12 shrink-0 items-center gap-1.5 rounded-pill px-3 font-semibold text-navy hover:bg-navy-50"
    >
      <MessagesSquare aria-hidden className="size-5" />
      <span className="max-sm:sr-only">{t("nav")}</span>
    </Link>
  );
}

/** Header + content column for logged-in pages. Final shells (BottomNav/Sidebar) come in B14. */
export function AppShell({ wide = false, children }: { wide?: boolean; children: ReactNode }) {
  const t = useTranslations("common");
  const locale = useLocale();
  const me = useMe().data;
  const logout = useLogout();
  const wordmark = WORDMARKS[locale === "en" ? "en" : "bn"];

  return (
    <div className="flex min-h-dvh flex-col">
      {/* Reports print without the app chrome. */}
      <header className="border-b border-border-1 bg-white print:hidden">
        {/* `relative`: the notification panel hangs from this row on phones. */}
        <div className="relative mx-auto flex min-h-14 w-full max-w-(--content-max) items-center gap-1 px-4 py-1.5 sm:gap-2 md:px-8">
          <Link href={me ? homePathFor(me) : "/"} className="mr-auto rounded-sm">
            <Image
              src={wordmark.src}
              alt={t("appName")}
              width={wordmark.width}
              height={34}
              className="h-8.5 w-auto"
            />
          </Link>
          {isPanelReviewer(me) && (
            <>
              <ReviewsLink />
              <ChildrenLink />
            </>
          )}
          {me?.role === "specialist" && me.counsellor_since && <SessionsLink />}
          {/* Admins never deal with children, so they get no notifications. */}
          {me && me.role !== "admin" && <NotificationBell />}
          {me?.role === "parent" && (
            <Link
              href="/settings"
              aria-label={t("settings")}
              title={t("settings")}
              className="inline-flex size-12 shrink-0 items-center justify-center rounded-full text-navy hover:bg-navy-50"
            >
              <Settings aria-hidden className="size-5.5" />
            </Link>
          )}
          <LanguageToggle />
          <Button variant="ghost" size="sm" icon={LogOut} onClick={() => void logout()}>
            {/* Icon-only on phones, where the header has no room for the label. */}
            <span className="max-sm:sr-only">{t("logout")}</span>
          </Button>
        </div>
      </header>
      <main
        className={cx(
          "mx-auto flex w-full flex-1 flex-col px-5 pt-6 pb-10 md:px-8 print:max-w-none print:p-0",
          wide ? "max-w-(--content-max)" : "max-w-(--reading-max)",
        )}
      >
        {children}
      </main>
    </div>
  );
}
