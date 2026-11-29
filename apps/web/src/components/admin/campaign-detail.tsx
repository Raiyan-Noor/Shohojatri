"use client";

import { AlertTriangle, Megaphone, Send, Trash2, Wallet } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";

import { CampaignForm } from "@/components/admin/campaign-form";
import { CampaignStatusBadge } from "@/components/admin/campaign-status-badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ConfirmSheet } from "@/components/ui/confirm-sheet";
import { StateView } from "@/components/ui/state-view";
import { useErrorMessage } from "@/lib/api/error-message";
import { useSmsAvailable } from "@/lib/app/client-config";
import {
  useCampaign,
  useCancelCampaign,
  useDeleteCampaign,
  usePreviewCampaign,
  useSendCampaign,
  useSendSmsBatch,
  type Reach,
} from "@/lib/campaigns/queries";
import { useRouter } from "@/lib/i18n/navigation";

type Asking = "send" | "delete" | "cancel" | null;

/** One notice: edit it while it is a draft, check who it reaches, send it, then drive the SMS
 *  batches (COMPANION_SPEC §17.5). */
export function CampaignDetail({ id }: { id: number }) {
  const t = useTranslations("admin.campaigns");
  const tCommon = useTranslations("common");
  const locale = useLocale();
  const errorMessage = useErrorMessage();
  const router = useRouter();
  const smsAvailable = useSmsAvailable();
  const detail = useCampaign(id);

  const preview = usePreviewCampaign(id);
  const send = useSendCampaign(id);
  const batch = useSendSmsBatch(id);
  const cancel = useCancelCampaign(id);
  const remove = useDeleteCampaign(id);
  const [asking, setAsking] = useState<Asking>(null);
  const [notice, setNotice] = useState<string>();

  if (detail.isLoading) return <StateView kind="loading" />;
  if (!detail.data) return <StateView kind="error" />;

  const { campaign, reach, sms } = detail.data;
  const shownReach = preview.data?.reach ?? reach;
  const title = locale === "en" ? campaign.title_en : campaign.title_bn;
  const body = locale === "en" ? campaign.body_en : campaign.body_bn;
  const isDraft = campaign.status === "draft";
  const isSending = campaign.status === "sending";

  async function run(action: () => Promise<unknown>) {
    setNotice(undefined);
    try {
      await action();
      setAsking(null);
    } catch (error) {
      setNotice(errorMessage(error));
      setAsking(null);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="m-0 font-display text-h1 font-bold text-text-1">{title}</h1>
          <p className="mt-1.5 mb-0 text-body text-text-2">
            {campaign.source_name} &middot; {t(`kind.${campaign.kind}`)}
          </p>
        </div>
        <CampaignStatusBadge status={campaign.status} />
      </div>

      {notice && (
        <p role="alert" className="m-0 rounded-md bg-danger-bg px-4 py-3 text-[15px] text-danger">
          {notice}
        </p>
      )}

      {!isDraft && (
        <Card tone="flat">
          <p className="m-0 whitespace-pre-wrap text-body leading-[1.6] text-text-1">{body}</p>
        </Card>
      )}

      <ReachPanel reach={shownReach} sendSms={campaign.send_sms} />

      {isDraft && campaign.send_sms && (
        <>
          {preview.data && (
            <p className="m-0 text-small text-text-2">
              {t("reachEstimate", { count: preview.data.estimated_sms_messages })}
              {" · "}
              {sms.encoding_bn === "ucs2" ? "UCS-2" : "GSM-7"}
            </p>
          )}
          {/* The parent may be billed for each message, so this sits next to the Send button. */}
          <Note icon={Wallet}>{t("chargeWarning")}</Note>
          {!smsAvailable && <Note icon={AlertTriangle}>{t("smsUnavailableNote")}</Note>}
        </>
      )}

      {isDraft && (
        <>
          <div className="flex flex-wrap gap-3">
            <Button
              variant="secondary"
              loading={preview.isPending}
              onClick={() => void run(() => preview.mutateAsync())}
            >
              {t("preview")}
            </Button>
            <Button icon={Send} onClick={() => setAsking("send")}>
              {t("send")}
            </Button>
            <Button variant="ghost" icon={Trash2} onClick={() => setAsking("delete")}>
              {t("delete")}
            </Button>
          </div>
          <details>
            <summary className="inline-flex min-h-12 cursor-pointer items-center font-semibold text-text-link">
              {t("save")}
            </summary>
            <div className="pt-4">
              <CampaignForm campaign={campaign} />
            </div>
          </details>
        </>
      )}

      {isSending && (
        <div className="flex flex-wrap items-center gap-3">
          <Button
            icon={Send}
            loading={batch.isPending}
            onClick={() => void run(() => batch.mutateAsync())}
          >
            {t("sendSmsBatch")}
          </Button>
          <Button variant="ghost" onClick={() => setAsking("cancel")}>
            {t("cancel")}
          </Button>
          <span aria-live="polite" className="text-small font-semibold text-text-2">
            {batch.data &&
              (batch.data.remaining === 0
                ? t("sendDone")
                : t("sending", {
                    done: batch.data.sent,
                    total: batch.data.sent + batch.data.remaining,
                  }))}
          </span>
        </div>
      )}

      {asking === "send" && (
        <ConfirmSheet
          title={t("sendConfirm", { count: shownReach.targeted })}
          body={campaign.send_sms ? t("chargeWarning") : undefined}
          confirmLabel={t("send")}
          cancelLabel={tCommon("close")}
          icon={Send}
          busy={send.isPending}
          onConfirm={() => void run(() => send.mutateAsync())}
          onClose={() => setAsking(null)}
        />
      )}
      {asking === "delete" && (
        <ConfirmSheet
          title={t("deleteConfirm")}
          confirmLabel={t("delete")}
          cancelLabel={tCommon("close")}
          icon={Trash2}
          danger
          busy={remove.isPending}
          onConfirm={() =>
            void run(async () => {
              await remove.mutateAsync();
              router.replace("/admin/campaigns");
            })
          }
          onClose={() => setAsking(null)}
        />
      )}
      {asking === "cancel" && (
        <ConfirmSheet
          title={t("cancelConfirm")}
          confirmLabel={t("cancel")}
          cancelLabel={tCommon("close")}
          danger
          busy={cancel.isPending}
          onConfirm={() => void run(() => cancel.mutateAsync())}
          onClose={() => setAsking(null)}
        />
      )}
    </div>
  );
}

/** Where the audience actually goes. The skip reasons are shown rather than hidden: it is the
 *  honest picture of how little SMS reaches, which is the useful number. */
function ReachPanel({ reach, sendSms }: { reach: Reach; sendSms: boolean }) {
  const t = useTranslations("admin.campaigns");
  const tSkipped = useTranslations("admin.campaigns.skipped");
  type SkipKey = Parameters<typeof tSkipped>[0];
  const skipped = Object.entries(reach.skipped).filter(([key]) => key !== "skipped_not_requested");

  return (
    <Card className="flex flex-col gap-3">
      <dl className="m-0 grid grid-cols-[1fr_auto] gap-x-4 gap-y-2 text-body">
        <Row label={t("reachTargeted")} value={reach.targeted} />
        <Row label={t("reachInApp")} value={reach.in_app} icon />
        {sendSms && <Row label={t("reachSms")} value={reach.sms_queued} />}
      </dl>
      {sendSms && skipped.length > 0 && (
        <div className="flex flex-col gap-1.5 border-t border-border-1 pt-3">
          <span className="text-small font-semibold text-text-2">{t("skippedTitle")}</span>
          <ul className="m-0 flex list-none flex-col gap-1 p-0 text-small text-text-2">
            {skipped.map(([key, count]) => (
              <li key={key} className="flex justify-between gap-4">
                <span>{tSkipped(key as SkipKey)}</span>
                <span className="font-semibold">{count}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}

function Row({ label, value, icon }: { label: string; value: number; icon?: boolean }) {
  return (
    <>
      <dt className="m-0 flex items-center gap-2 text-text-2">
        {icon && <Megaphone aria-hidden className="size-4.5" />}
        {label}
      </dt>
      <dd className="m-0 text-right font-semibold text-text-1">{value}</dd>
    </>
  );
}

function Note({ icon: Icon, children }: { icon: typeof Wallet; children: React.ReactNode }) {
  return (
    <Card tone="warm" className="flex gap-2.5 p-3.5 text-[15px] text-amber-ink">
      <Icon aria-hidden className="mt-0.5 size-5 shrink-0" />
      <span>{children}</span>
    </Card>
  );
}
