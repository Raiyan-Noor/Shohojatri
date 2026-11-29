import { ReferralSheetPage } from "@/components/reports/referral-sheet";
import { pageMetadata } from "@/lib/i18n/metadata";
import { screeningIdFrom } from "@/lib/screening/screening-id";

export const generateMetadata = pageMetadata("referralSheet");

/** The parent's printable "take this to your doctor" sheet (SCREENING_SPEC §7, §12). */
export default async function ReferralPage({
  params,
}: PageProps<"/[locale]/screenings/[id]/referral">) {
  return <ReferralSheetPage screeningId={await screeningIdFrom(params)} />;
}
