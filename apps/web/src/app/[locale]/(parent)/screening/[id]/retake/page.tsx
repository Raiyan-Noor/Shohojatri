import { RetakeRequest } from "@/components/screening/retake-request";
import { pageMetadata } from "@/lib/i18n/metadata";
import { screeningIdFrom } from "@/lib/screening/screening-id";

export const generateMetadata = pageMetadata("screeningRetake");

export default async function RetakePage({ params }: PageProps<"/[locale]/screening/[id]/retake">) {
  return <RetakeRequest screeningId={await screeningIdFrom(params)} />;
}
