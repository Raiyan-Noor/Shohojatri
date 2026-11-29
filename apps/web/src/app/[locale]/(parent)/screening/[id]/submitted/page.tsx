import { PendingScreen } from "@/components/screening/pending-screen";
import { pageMetadata } from "@/lib/i18n/metadata";
import { screeningIdFrom } from "@/lib/screening/screening-id";

export const generateMetadata = pageMetadata("screeningPending");

export default async function PendingPage({
  params,
}: PageProps<"/[locale]/screening/[id]/submitted">) {
  return <PendingScreen screeningId={await screeningIdFrom(params)} />;
}
