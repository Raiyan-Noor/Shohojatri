import type { ReactNode } from "react";

import { AppShell } from "@/components/app/app-shell";
import { RequireRole } from "@/components/auth/gates";

/** Counselling sessions (COUNSELLING_SPEC): shared by the parent who books and the doctor who
 *  counsels, so both roles get in here and each page's gate decides the rest. Wide, because a
 *  doctor often counsels from a laptop; parent pages narrow themselves. */
export default function CounsellingLayout({ children }: { children: ReactNode }) {
  return (
    <RequireRole role={["parent", "specialist"]}>
      <AppShell wide>{children}</AppShell>
    </RequireRole>
  );
}
