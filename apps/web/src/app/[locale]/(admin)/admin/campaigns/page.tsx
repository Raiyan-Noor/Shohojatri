import { CampaignsAdmin } from "@/components/admin/campaigns-admin";
import { pageMetadata } from "@/lib/i18n/metadata";

export const generateMetadata = pageMetadata("adminCampaigns");

export default function AdminCampaignsPage() {
  return <CampaignsAdmin />;
}
