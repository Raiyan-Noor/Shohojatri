import { notFound } from "next/navigation";

import { BookingDetail } from "@/components/counselling/booking-detail";
import { CounsellingGate } from "@/components/counselling/counselling-gate";
import { pageMetadata } from "@/lib/i18n/metadata";

export const generateMetadata = pageMetadata("counsellingSession");

export default async function BookingPage({
  params,
}: PageProps<"/[locale]/counselling/bookings/[id]">) {
  const id = Number((await params).id);
  if (!Number.isInteger(id) || id <= 0) notFound();
  return (
    <CounsellingGate>
      <BookingDetail bookingId={id} />
    </CounsellingGate>
  );
}
