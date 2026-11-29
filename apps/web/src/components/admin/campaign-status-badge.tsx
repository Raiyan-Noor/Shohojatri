import { useTranslations } from "next-intl";

import { cx } from "@/lib/cx";
import type { Campaign } from "@/lib/campaigns/queries";

type Status = Campaign["status"];

// Calm, not alarming, and never colour alone: the label always carries the meaning.
const TONES: Record<Status, string> = {
  draft: "bg-n-100 text-text-2",
  sending: "bg-sky-50 text-teal-ink",
  sent: "bg-sprout-50 text-leaf-ink",
  cancelled: "bg-amber-50 text-amber-ink",
};

export function CampaignStatusBadge({ status }: { status: Status }) {
  const t = useTranslations("admin.campaigns.status");
  return (
    <span
      className={cx(
        "inline-flex min-h-8 items-center rounded-pill px-3 text-small font-semibold",
        TONES[status],
      )}
    >
      {t(status)}
    </span>
  );
}
