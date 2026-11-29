import { CampaignForm } from "@/components/admin/campaign-form";
import { pageMetadata } from "@/lib/i18n/metadata";

export const generateMetadata = pageMetadata("adminNewCampaign");

export default function NewCampaignPage() {
  return <CampaignForm />;
}
