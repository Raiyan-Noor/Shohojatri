"use client";

import { Plus } from "lucide-react";
import { useFormatter, useLocale, useTranslations } from "next-intl";

import { CampaignStatusBadge } from "@/components/admin/campaign-status-badge";
import { buttonClasses } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { StateView } from "@/components/ui/state-view";
import { useCampaigns, type Campaign } from "@/lib/campaigns/queries";
import { Link } from "@/lib/i18n/navigation";

/** `/admin/campaigns`: every notice, newest first (COMPANION_SPEC §17). */
export function CampaignsAdmin() {
  const t = useTranslations("admin.campaigns");
  const campaigns = useCampaigns();

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="m-0 font-display text-h1 font-bold text-text-1">{t("title")}</h1>
          <p className="mt-1.5 mb-0 max-w-[60ch] text-body text-text-2">{t("subtitle")}</p>
        </div>
        <Link href="/admin/campaigns/new" className={buttonClasses({ size: "md" })}>
          <Plus aria-hidden className="size-5" />
          {t("new")}
        </Link>
      </div>

      {campaigns.isLoading && <StateView kind="loading" />}
      {campaigns.isError && <StateView kind="error" title={t("empty")} />}
      {campaigns.data?.length === 0 && <StateView kind="empty" title={t("empty")} />}
      {campaigns.data && campaigns.data.length > 0 && (
        <ul className="m-0 flex list-none flex-col gap-3 p-0">
          {campaigns.data.map((campaign) => (
            <li key={campaign.id}>
              <CampaignRow campaign={campaign} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function CampaignRow({ campaign }: { campaign: Campaign }) {
  const t = useTranslations("admin.campaigns");
  const locale = useLocale();
  const format = useFormatter();
  const title = locale === "en" ? campaign.title_en : campaign.title_bn;

  return (
    <Link href={`/admin/campaigns/${campaign.id}`} className="block no-underline">
      <Card tone="flat" className="flex flex-wrap items-center gap-x-4 gap-y-2 hover:border-blue">
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <span className="truncate font-semibold text-text-1">{title}</span>
          <span className="text-small text-text-2">
            {campaign.source_name} &middot; {t(`kind.${campaign.kind}`)} &middot;{" "}
            {format.dateTime(new Date(campaign.created_at), { dateStyle: "medium" })}
          </span>
        </div>
        <CampaignStatusBadge status={campaign.status} />
      </Card>
    </Link>
  );
}
