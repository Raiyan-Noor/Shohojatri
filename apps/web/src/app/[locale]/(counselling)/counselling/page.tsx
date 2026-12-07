import { CounsellingGate } from "@/components/counselling/counselling-gate";
import { CounsellingHome } from "@/components/counselling/counselling-home";
import { pageMetadata } from "@/lib/i18n/metadata";

export const generateMetadata = pageMetadata("counselling");

export default function CounsellingPage() {
  return (
    <CounsellingGate>
      <CounsellingHome />
    </CounsellingGate>
  );
}
