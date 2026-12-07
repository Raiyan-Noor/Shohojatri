import { notFound } from "next/navigation";

import { BookingFlow } from "@/components/counselling/booking-flow";
import { CounsellingGate } from "@/components/counselling/counselling-gate";
import { pageMetadata } from "@/lib/i18n/metadata";

export const generateMetadata = pageMetadata("counsellingBook");

export default async function BookPage({
  params,
}: PageProps<"/[locale]/counselling/book/[counsellorId]">) {
  const id = Number((await params).counsellorId);
  if (!Number.isInteger(id) || id <= 0) notFound();
  return (
    <CounsellingGate who="parent">
      <BookingFlow counsellorId={id} />
    </CounsellingGate>
  );
}
