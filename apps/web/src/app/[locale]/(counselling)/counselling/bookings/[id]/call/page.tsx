import { notFound } from "next/navigation";

import { CallScreen } from "@/components/calls/call-screen";
import { CounsellingGate } from "@/components/counselling/counselling-gate";
import { pageMetadata } from "@/lib/i18n/metadata";

export const generateMetadata = pageMetadata("counsellingCall");

/** The only route that loads `livekit-client` (lazily, from lib/calls/use-call.ts). */
export default async function CallPage({
  params,
}: PageProps<"/[locale]/counselling/bookings/[id]/call">) {
  const id = Number((await params).id);
  if (!Number.isInteger(id) || id <= 0) notFound();
  return (
    <CounsellingGate>
      <CallScreen bookingId={id} />
    </CounsellingGate>
  );
}
