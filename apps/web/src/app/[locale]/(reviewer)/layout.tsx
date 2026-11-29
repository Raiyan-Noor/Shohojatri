"use client";

import type { ReactNode } from "react";

import { AppShell } from "@/components/app/app-shell";
import { RequirePanelReviewer } from "@/components/auth/gates";

/**
 * The doctor's review workspace. A separate group from `(specialist)` on purpose: this needs
 * `AppShell wide` because doctors review on a laptop, while the specialist home stays
 * mobile-first — and the panel check belongs in exactly one gate.
 */
export default function ReviewerLayout({ children }: { children: ReactNode }) {
  return (
    <RequirePanelReviewer>
      <AppShell wide>{children}</AppShell>
    </RequirePanelReviewer>
  );
}
