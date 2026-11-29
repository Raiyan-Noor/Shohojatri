import { CampaignDetail } from "@/components/admin/campaign-detail";
import { pageMetadata } from "@/lib/i18n/metadata";

export const generateMetadata = pageMetadata("adminCampaign");

export default async function CampaignPage({
  params,
}: PageProps<"/[locale]/admin/campaigns/[id]">) {
  const { id } = await params;
  return <CampaignDetail id={Number(id)} />;
}
