"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import { Save } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo } from "react";
import { useForm, useWatch } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import { SelectField, TextAreaField, TextField } from "@/components/ui/text-field";
import { api, unwrap } from "@/lib/api/client";
import { useErrorMessage } from "@/lib/api/error-message";
import { showApiError } from "@/lib/api/form-errors";
import { smsSegments } from "@/lib/campaigns/sms-length";
import {
  useCreateCampaign,
  useUpdateCampaign,
  type Campaign,
  type CreateCampaign,
} from "@/lib/campaigns/queries";
import { useRouter } from "@/lib/i18n/navigation";

type DistrictKey = Parameters<ReturnType<typeof useTranslations<"districts">>>[0];
type DivisionKey = Parameters<ReturnType<typeof useTranslations<"divisions">>>[0];

const ROLES = ["parent", "teacher", "specialist"] as const;

/** Write or edit a notice. Only a draft can be edited, which the caller enforces by not
 *  rendering this for anything else. */
export function CampaignForm({ campaign }: { campaign?: Campaign }) {
  const t = useTranslations("admin.campaigns");
  const tv = useTranslations("auth.validation");
  const tDistricts = useTranslations("districts");
  const tDivisions = useTranslations("divisions");
  const errorMessage = useErrorMessage();
  const router = useRouter();
  const create = useCreateCampaign();
  const update = useUpdateCampaign(campaign?.id ?? 0);

  const districts = useQuery({
    queryKey: ["districts"],
    queryFn: () => unwrap(api.GET("/api/v1/districts")),
    staleTime: Infinity,
  });

  const schema = useMemo(
    () =>
      z.object({
        kind: z.enum(["informative", "promotional"]),
        source_name: z.string().trim().min(1, tv("required")),
        title_bn: z.string().trim().min(1, tv("required")),
        title_en: z.string().trim().min(1, tv("required")),
        body_bn: z.string().trim().min(1, tv("required")),
        body_en: z.string().trim().min(1, tv("required")),
        sms_text_bn: z.string().trim(),
        sms_text_en: z.string().trim(),
        audience: z.enum(["everyone", "district"]),
        district: z.string().trim(),
        roles: z.array(z.enum(ROLES)).min(1, tv("required")),
        send_sms: z.boolean(),
      }),
    [tv],
  );

  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: {
      kind: campaign?.kind ?? "informative",
      source_name: campaign?.source_name ?? "Shohojatri",
      title_bn: campaign?.title_bn ?? "",
      title_en: campaign?.title_en ?? "",
      body_bn: campaign?.body_bn ?? "",
      body_en: campaign?.body_en ?? "",
      sms_text_bn: campaign?.sms_text_bn ?? "",
      sms_text_en: campaign?.sms_text_en ?? "",
      audience: campaign?.audience ?? "everyone",
      district: campaign?.district ?? "",
      roles: (campaign?.roles as (typeof ROLES)[number][]) ?? ["parent"],
      send_sms: campaign?.send_sms ?? false,
    },
  });
  const { errors, isSubmitting } = form.formState;
  const [audience, sendSms, smsBn, smsEn, kind, roles] = useWatch({
    control: form.control,
    name: ["audience", "send_sms", "sms_text_bn", "sms_text_en", "kind", "roles"],
  });

  const onSubmit = form.handleSubmit(async (values) => {
    const body: CreateCampaign = {
      ...values,
      district: values.audience === "district" ? values.district : null,
    };
    try {
      const saved = campaign ? await update.mutateAsync(body) : await create.mutateAsync(body);
      router.push(`/admin/campaigns/${saved.id}`);
    } catch (error) {
      showApiError(error, form.setError, errorMessage(error));
    }
  });

  return (
    <form noValidate onSubmit={onSubmit} className="flex flex-col gap-5">
      <Card className="flex flex-col gap-4">
        <SelectField label={t("kindLabel")} hint={t(`kindHelp.${kind}`)} {...form.register("kind")}>
          <option value="informative">{t("kind.informative")}</option>
          <option value="promotional">{t("kind.promotional")}</option>
        </SelectField>
        <TextField
          label={t("sourceName")}
          hint={t("sourceNameHint")}
          error={errors.source_name?.message}
          {...form.register("source_name")}
        />
      </Card>

      {/* Both languages always, so nobody receives a notice they cannot read (CLAUDE.md §6). */}
      <Card className="flex flex-col gap-4">
        <TextField
          label={t("titleLabel", { language: "বাংলা" })}
          error={errors.title_bn?.message}
          {...form.register("title_bn")}
        />
        <TextAreaField
          label={t("bodyLabel", { language: "বাংলা" })}
          rows={4}
          error={errors.body_bn?.message}
          {...form.register("body_bn")}
        />
        <TextField
          label={t("titleLabel", { language: "English" })}
          error={errors.title_en?.message}
          {...form.register("title_en")}
        />
        <TextAreaField
          label={t("bodyLabel", { language: "English" })}
          rows={4}
          error={errors.body_en?.message}
          {...form.register("body_en")}
        />
      </Card>

      <Card className="flex flex-col gap-4">
        <div className="flex items-start gap-3">
          <div className="flex flex-1 flex-col gap-0.5">
            <span className="font-semibold text-text-1">{t("sendSms")}</span>
            <span className="text-small leading-[1.6] text-text-2">{t("sendSmsHint")}</span>
          </div>
          <Switch
            checked={sendSms}
            onChange={(value) => form.setValue("send_sms", value)}
            label={t("sendSms")}
          />
        </div>
        {sendSms && (
          <>
            <TextAreaField
              label={t("smsLabel", { language: "বাংলা" })}
              hint={t("smsHint")}
              rows={3}
              error={errors.sms_text_bn?.message}
              {...form.register("sms_text_bn")}
            />
            <SegmentCount text={smsBn} />
            <TextAreaField
              label={t("smsLabel", { language: "English" })}
              rows={3}
              error={errors.sms_text_en?.message}
              {...form.register("sms_text_en")}
            />
            <SegmentCount text={smsEn} />
          </>
        )}
      </Card>

      <Card className="flex flex-col gap-4">
        <SelectField label={t("audienceLabel")} {...form.register("audience")}>
          <option value="everyone">{t("audience.everyone")}</option>
          <option value="district">{t("audience.district")}</option>
        </SelectField>
        {audience === "district" && (
          <SelectField
            label={t("districtLabel")}
            hint={t("districtHint")}
            error={errors.district?.message}
            {...form.register("district")}
          >
            <option value="">{"—"}</option>
            {Object.entries(districts.data ?? {}).map(([division, codes]) => (
              <optgroup key={division} label={tDivisions(division as DivisionKey)}>
                {codes.map((code) => (
                  <option key={code} value={code}>
                    {tDistricts(code as DistrictKey)}
                  </option>
                ))}
              </optgroup>
            ))}
          </SelectField>
        )}
        <fieldset className="m-0 flex flex-col gap-2 border-0 p-0">
          <legend className="mb-1 p-0 text-[15px] font-semibold text-text-1">
            {t("rolesLabel")}
          </legend>
          {ROLES.map((role) => (
            <label key={role} className="flex min-h-11 items-center gap-2.5 text-body">
              <input
                type="checkbox"
                value={role}
                checked={roles.includes(role)}
                onChange={(event) =>
                  form.setValue(
                    "roles",
                    event.target.checked ? [...roles, role] : roles.filter((name) => name !== role),
                  )
                }
                className="size-5 accent-navy"
              />
              {t(`role.${role}`)}
            </label>
          ))}
          {errors.roles?.message && (
            <p className="m-0 text-small text-danger">{errors.roles.message}</p>
          )}
        </fieldset>
      </Card>

      {errors.root?.message && (
        <p role="alert" className="m-0 rounded-md bg-danger-bg px-4 py-3 text-[15px] text-danger">
          {errors.root.message}
        </p>
      )}
      <Button type="submit" size="lg" icon={Save} loading={isSubmitting}>
        {t("save")}
      </Button>
    </form>
  );
}

/** Live per-message cost. Bangla is UCS-2, so a segment holds 70 characters and not 160 —
 *  without this an admin cannot tell that two short lines cost three messages. */
function SegmentCount({ text }: { text: string }) {
  const t = useTranslations("admin.campaigns");
  const { segments, length } = smsSegments(text);
  if (!text) return null;
  const key = segments > 1 ? "segmentsWarning" : "segments";
  return (
    <p className={segments > 1 ? "m-0 text-small text-amber-ink" : "m-0 text-small text-text-2"}>
      {t(key, { count: segments, characters: length })}
    </p>
  );
}
