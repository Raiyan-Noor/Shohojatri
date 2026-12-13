"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CircleCheck, Smartphone, Wallet } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { OtpInput } from "@/components/auth/otp-input";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api, unwrap } from "@/lib/api/client";
import { useErrorMessage } from "@/lib/api/error-message";
import { ME_KEY, useMe } from "@/lib/auth/session";

/** Connecting the user's Banglalink number to Shohojatri's SMS service.
 *
 *  ShohoBD is a masked-number AppLink app: SMS and the ৳10 charge reach a parent only through
 *  the id AppLink returns when they type its code (apps/api/app/core/subscribers.py). That code
 *  also subscribes the number at a daily charge, so the charge is stated before the button. */
export function SmsConnect({ compact = false }: { compact?: boolean }) {
  const t = useTranslations("settings.messages.connect");
  const errorMessage = useErrorMessage();
  const queryClient = useQueryClient();
  const me = useMe().data;
  const [token, setToken] = useState<string | null>(null);
  const [otp, setOtp] = useState("");

  const start = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/me/sms-connection")),
    onSuccess: (started) => {
      setToken(started.token);
      setOtp("");
    },
  });
  const verify = useMutation({
    mutationFn: (body: { token: string; otp: string }) =>
      unwrap(api.POST("/api/v1/me/sms-connection/verify", { body })),
    onSuccess: (user) => queryClient.setQueryData(ME_KEY, user),
  });

  if (!me) return null;
  if (me.sms_connected) {
    return compact ? null : (
      <p className="m-0 flex items-center gap-2 text-[15px] font-semibold text-leaf-ink">
        <CircleCheck aria-hidden className="size-5" />
        {t("connected")}
      </p>
    );
  }

  return (
    <Card tone="warm" className="flex flex-col gap-3 p-4">
      <div className="flex items-start gap-3">
        <Smartphone aria-hidden className="mt-0.5 size-5 shrink-0 text-amber-ink" />
        <div className="flex flex-col gap-1">
          <b className="font-display text-h3 text-navy">{t("title")}</b>
          <p className="m-0 text-[15px] leading-[1.6] text-text-2">{t("body")}</p>
        </div>
      </div>
      <p className="m-0 flex gap-2 text-[15px] leading-[1.6] text-amber-ink">
        <Wallet aria-hidden className="mt-0.5 size-5 shrink-0" />
        <span>{t("charge")}</span>
      </p>

      {token === null ? (
        <>
          {start.isError && (
            <p role="alert" className="m-0 text-[15px] text-risk-high-ink">
              {errorMessage(start.error)}
            </p>
          )}
          <Button block loading={start.isPending} onClick={() => start.mutate()}>
            {t("send")}
          </Button>
        </>
      ) : (
        <>
          <p className="m-0 text-[15px] text-text-2">{t("codeBody")}</p>
          <OtpInput
            value={otp}
            onChange={setOtp}
            error={verify.isError ? errorMessage(verify.error) : undefined}
          />
          <Button
            block
            loading={verify.isPending}
            disabled={otp.length < 4}
            onClick={() => verify.mutate({ token, otp })}
          >
            {t("confirm")}
          </Button>
          <Button
            variant="secondary"
            block
            disabled={start.isPending}
            onClick={() => {
              setToken(null);
              verify.reset();
            }}
          >
            {t("startAgain")}
          </Button>
        </>
      )}
    </Card>
  );
}
