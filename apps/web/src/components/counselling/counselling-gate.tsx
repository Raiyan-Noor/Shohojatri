"use client";

import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { StateView } from "@/components/ui/state-view";
import { useClientConfig } from "@/lib/app/client-config";
import { useMe } from "@/lib/auth/session";

type Who = "parent" | "counsellor" | "either";

/** Counselling pages show only where the feature is on (LiveKit configured, §7.1) and to the
 *  right person. The API enforces both; this only decides what to show. */
export function CounsellingGate({ who = "either", children }: { who?: Who; children: ReactNode }) {
  const t = useTranslations("counselling");
  const config = useClientConfig();
  const me = useMe().data;
  if (config.isPending || !me) return <StateView kind="loading" />;
  const isParent = me.role === "parent";
  const isCounsellor = me.role === "specialist" && me.counsellor_since !== null;
  const allowed =
    who === "parent" ? isParent : who === "counsellor" ? isCounsellor : isParent || isCounsellor;
  if (!config.data?.counselling_available || !allowed) {
    return <StateView kind="empty" title={t("unavailableTitle")} message={t("unavailable")} />;
  }
  return children;
}
