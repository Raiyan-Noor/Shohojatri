import { CounsellingGate } from "@/components/counselling/counselling-gate";
import { CounsellorSettings } from "@/components/counselling/counsellor-settings";
import { pageMetadata } from "@/lib/i18n/metadata";

export const generateMetadata = pageMetadata("counsellingSettings");

export default function CounsellorSettingsPage() {
  return (
    <CounsellingGate who="counsellor">
      <CounsellorSettings />
    </CounsellingGate>
  );
}
