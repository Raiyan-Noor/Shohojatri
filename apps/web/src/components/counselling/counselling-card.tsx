"use client";

import { ArrowRight, MessagesSquare } from "lucide-react";
import { useTranslations } from "next-intl";

import { useCounsellingAvailable } from "@/lib/counselling/queries";
import { Link } from "@/lib/i18n/navigation";

/** The parent's way in from home: a short call with a doctor (COUNSELLING_SPEC). Hidden where
 *  calls aren't switched on. */
export function CounsellingCard() {
  const t = useTranslations("counselling.home");
  if (!useCounsellingAvailable()) return null;
  return (
    <Link
      href="/counselling"
      className="flex items-center gap-4 rounded-leaf border border-teal-100 bg-teal-50 px-4.5 py-4 text-text-1 no-underline hover:border-teal"
    >
      <span
        aria-hidden
        className="flex size-12 shrink-0 items-center justify-center rounded-full bg-white text-teal-deep"
      >
        <MessagesSquare className="size-6" />
      </span>
      <span className="flex flex-1 flex-col">
        <b className="font-display text-[18px] text-teal-deep">{t("cardTitle")}</b>
        <span className="text-small text-text-2">{t("cardBody")}</span>
      </span>
      <ArrowRight aria-hidden className="size-5 text-teal-deep" />
    </Link>
  );
}
