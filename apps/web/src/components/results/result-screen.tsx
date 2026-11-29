"use client";

import { useEffect } from "react";

import { QueryView } from "@/components/app/query-view";
import { StateView } from "@/components/ui/state-view";
import { useRouter } from "@/lib/i18n/navigation";
import { useScreening } from "@/lib/screening/queries";
import { resumePath } from "@/lib/screening/rules";

import { ApprovedResult } from "./approved-result";

/**
 * `/screening/[id]/result`.
 *
 * Only an **approved** screening has a result. Everything else is redirected through
 * `resumePath`, which remains the single source of truth for where a screening picks up:
 * waiting for the doctor, a retake request, or back into the flow.
 */
export function ResultScreen({ screeningId }: { screeningId: number }) {
  const screening = useScreening(screeningId);
  const router = useRouter();
  const elsewhere = screening.data && screening.data.status !== "approved";

  useEffect(() => {
    if (screening.data && elsewhere) router.replace(resumePath(screening.data));
  }, [screening.data, elsewhere, router]);

  if (elsewhere) return <StateView kind="loading" />;
  return (
    <QueryView query={screening}>{() => <ApprovedResult screeningId={screeningId} />}</QueryView>
  );
}
