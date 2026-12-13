"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Info, MessageSquare, Wallet } from "lucide-react";
import { useTranslations } from "next-intl";

import { Card } from "@/components/ui/card";
import { SelectField } from "@/components/ui/text-field";
import { Switch } from "@/components/ui/switch";
import { useToast } from "@/components/ui/use-toast";
import { api, unwrap } from "@/lib/api/client";
import { SmsConnect } from "@/components/parent/sms-connect";
import { useErrorMessage } from "@/lib/api/error-message";
import { useSmsAvailable } from "@/lib/app/client-config";
import { isBanglalink } from "@/lib/auth/rules";
import { ME_KEY, useMe } from "@/lib/auth/session";

type DistrictKey = Parameters<ReturnType<typeof useTranslations<"districts">>>[0];
type DivisionKey = Parameters<ReturnType<typeof useTranslations<"divisions">>>[0];

type Preferences = {
  informative?: boolean;
  promotional?: boolean;
  district?: string | null;
};

/** "Messages from Shohojatri" in Settings (COMPANION_SPEC §17.4).
 *
 *  Both switches start off and only the user turns them on. The charge note is shown next to
 *  them rather than buried, because the operator bills the parent for each SMS. */
export function SmsPreferences() {
  const t = useTranslations("settings.messages");
  const tDistricts = useTranslations("districts");
  const tDivisions = useTranslations("divisions");
  const errorMessage = useErrorMessage();
  const queryClient = useQueryClient();
  const [toast, showToast] = useToast();
  const me = useMe().data;
  const smsAvailable = useSmsAvailable();

  const districts = useQuery({
    queryKey: ["districts"],
    queryFn: () => unwrap(api.GET("/api/v1/districts")),
    staleTime: Infinity,
  });

  const save = useMutation({
    mutationFn: (body: Preferences) => unwrap(api.PUT("/api/v1/me/sms-preferences", { body })),
    onSuccess: (user) => {
      queryClient.setQueryData(ME_KEY, user);
      showToast(t("saved"));
    },
    onError: (error) => showToast(errorMessage(error)),
  });

  if (!me) return null;
  const stopped = me.sms_stopped_at !== null;

  return (
    <Card className="flex flex-col gap-4">
      <div className="flex items-start gap-3">
        <span className="flex size-11 shrink-0 items-center justify-center rounded-[14px] bg-sky-50 text-teal-ink">
          <MessageSquare aria-hidden className="size-5.5" />
        </span>
        <div className="flex flex-1 flex-col gap-1">
          <h2 className="m-0 font-display text-h3 font-bold">{t("title")}</h2>
          <p className="m-0 text-[15px] leading-[1.6] text-text-2">{t("body")}</p>
        </div>
      </div>

      {/* A STOP text outranks the switches, so say so before showing them. */}
      {stopped && (
        <Card tone="warm" className="flex flex-col gap-1 p-3.5 text-[15px] text-amber-ink">
          <strong className="font-semibold">{t("stoppedTitle")}</strong>
          <span>{t("stoppedBody")}</span>
        </Card>
      )}

      {/* The switches are consent; this is what lets AppLink actually reach the number. */}
      {smsAvailable && me.phone && isBanglalink(me.phone) && <SmsConnect />}

      <fieldset className="m-0 flex flex-col gap-3.5 border-0 p-0" disabled={save.isPending}>
        <Toggle
          label={t("informative")}
          help={t("informativeHelp")}
          checked={me.sms_informative_opt_in_at !== null}
          onChange={(informative) => save.mutate({ informative })}
        />
        <Toggle
          label={t("promotional")}
          help={t("promotionalHelp")}
          checked={me.sms_promotional_opt_in_at !== null}
          onChange={(promotional) => save.mutate({ promotional })}
        />
      </fieldset>

      <Note icon={Wallet} tone="warm">
        {t("chargeNote")}
      </Note>
      {!me.phone && <Note icon={Info}>{t("noPhone")}</Note>}
      {!smsAvailable && <Note icon={Info}>{t("unavailable")}</Note>}
      <Note icon={Info}>{t("operatorNote")}</Note>
      <p className="m-0 text-small text-text-3">{t("stopNote")}</p>

      <p aria-live="polite" className="m-0 min-h-5 text-small font-semibold text-leaf-ink">
        {toast}
      </p>

      <SelectField
        label={t("districtLabel")}
        hint={t("districtHint")}
        value={me.district ?? ""}
        disabled={save.isPending || districts.isLoading}
        onChange={(event) => save.mutate({ district: event.target.value || null })}
      >
        <option value="">{t("districtNone")}</option>
        {Object.entries(districts.data ?? {}).map(([division, codes]) => (
          // The codes come from the API at runtime; the names are in the catalogue, so the key
          // is cast the same way the chat's suggestion keys are.
          <optgroup key={division} label={tDivisions(division as DivisionKey)}>
            {codes.map((code) => (
              <option key={code} value={code}>
                {tDistricts(code as DistrictKey)}
              </option>
            ))}
          </optgroup>
        ))}
      </SelectField>
    </Card>
  );
}

function Toggle({
  label,
  help,
  checked,
  onChange,
}: {
  label: string;
  help: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <div className="flex items-start gap-3">
      <div className="flex flex-1 flex-col gap-0.5">
        <span className="font-semibold text-text-1">{label}</span>
        <span className="text-small leading-[1.6] text-text-2">{help}</span>
      </div>
      <Switch checked={checked} onChange={onChange} label={label} />
    </div>
  );
}

function Note({
  icon: Icon,
  tone = "calm",
  children,
}: {
  icon: typeof Info;
  tone?: "calm" | "warm";
  children: React.ReactNode;
}) {
  return (
    <Card
      tone={tone}
      className={
        tone === "warm"
          ? "flex gap-2.5 p-3.5 text-[15px] text-amber-ink"
          : "flex gap-2.5 p-3.5 text-[15px] text-teal-ink"
      }
    >
      <Icon aria-hidden className="mt-0.5 size-5 shrink-0" />
      <span>{children}</span>
    </Card>
  );
}
