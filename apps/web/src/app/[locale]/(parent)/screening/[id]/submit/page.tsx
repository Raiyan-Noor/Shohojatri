import { SubmitStep } from "@/components/screening/submit-step";
import { pageMetadata } from "@/lib/i18n/metadata";
import { screeningIdFrom } from "@/lib/screening/screening-id";

export const generateMetadata = pageMetadata("screeningSubmit");

export default async function SubmitPage({ params }: PageProps<"/[locale]/screening/[id]/submit">) {
  return <SubmitStep screeningId={await screeningIdFrom(params)} />;
}
