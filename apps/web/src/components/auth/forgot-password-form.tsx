"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Check, CircleCheck, Info, Lock, Smartphone, Wallet } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { z } from "zod";

import { AuthScreen, FormAlert } from "@/components/auth/auth-screen";
import { OtpInput } from "@/components/auth/otp-input";
import { PasswordRules } from "@/components/auth/password-rules";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { TextField } from "@/components/ui/text-field";
import { api, unwrap } from "@/lib/api/client";
import { useErrorMessage } from "@/lib/api/error-message";
import { showApiError } from "@/lib/api/form-errors";
import { normalizePhone, passwordIsAcceptable, toLatinDigits } from "@/lib/auth/rules";
import { homePathFor, useSaveLocale, useSetMe } from "@/lib/auth/session";
import { cx } from "@/lib/cx";
import { useRouter } from "@/lib/i18n/navigation";
import type { routing } from "@/lib/i18n/routing";

type Locale = (typeof routing.locales)[number];

/** Matches the API's own reuse window: a repeat request inside 60 seconds returns the same code
 *  and sends no second SMS, so the button stays disabled until then rather than quietly doing
 *  nothing. */
const RESEND_AFTER_SECONDS = 60;

/** Reset a forgotten password with an SMS code (COMPANION_SPEC §3.1).
 *
 *  The reset id and token live in component state, never in the URL: they are capabilities, and
 *  a refresh losing them is the safe outcome — the screen then offers to start again. */
export function ForgotPasswordForm() {
  const [step, setStep] = useState<"number" | "code" | "password" | "done">("number");
  const [resetId, setResetId] = useState("");
  const [resetToken, setResetToken] = useState("");
  const [phone, setPhone] = useState("");

  const startAgain = () => {
    setResetId("");
    setResetToken("");
    setStep("number");
  };

  if (step === "number") {
    return (
      <AskForNumber
        onSent={(id, typedPhone) => {
          setResetId(id);
          setPhone(typedPhone);
          setStep("code");
        }}
      />
    );
  }
  if (step === "code") {
    return (
      <AskForCode
        resetId={resetId}
        phone={phone}
        onResent={setResetId}
        onVerified={(token) => {
          setResetToken(token);
          setStep("password");
        }}
        onStartAgain={startAgain}
      />
    );
  }
  if (step === "password") {
    return (
      <AskForPassword
        resetId={resetId}
        resetToken={resetToken}
        onDone={() => setStep("done")}
        onStartAgain={startAgain}
      />
    );
  }
  return <Done />;
}

/** Step 1 — the mobile number. */
function AskForNumber({ onSent }: { onSent: (resetId: string, phone: string) => void }) {
  const t = useTranslations("auth.forgot");
  const tv = useTranslations("auth.validation");
  const errorMessage = useErrorMessage();

  const schema = useMemo(
    () =>
      z.object({
        // Checked here as well as on the server, so a typo costs no request and no SMS.
        phone: z.string().refine((value) => normalizePhone(value) !== null, tv("phone")),
      }),
    [tv],
  );
  const form = useForm({ resolver: zodResolver(schema), defaultValues: { phone: "" } });
  const { errors, isSubmitting } = form.formState;

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      const started = await unwrap(
        api.POST("/api/v1/auth/password-reset/request", {
          body: { phone: normalizePhone(values.phone) ?? values.phone },
        }),
      );
      onSent(started.reset_id, values.phone.trim());
    } catch (error) {
      showApiError(error, form.setError, errorMessage(error));
    }
  });

  return (
    <AuthScreen backHref="/login" title={t("title")} subtitle={t("subtitle")}>
      <form noValidate onSubmit={onSubmit} className="flex flex-1 flex-col gap-5">
        <TextField
          label={t("phoneLabel")}
          icon={Smartphone}
          placeholder={t("phonePlaceholder")}
          autoComplete="tel"
          inputMode="tel"
          error={errors.phone?.message}
          {...form.register("phone")}
        />
        <Note icon={Info}>{t("operatorNote")}</Note>
        {/* Shown before a code is sent, never after: the operator bills the parent for it. */}
        <Note icon={Wallet} tone="warm">
          {t("chargeNote")}
        </Note>
        <div className="mt-auto flex flex-col gap-2 pt-4">
          <FormAlert message={errors.root?.message} />
          <Button type="submit" size="lg" block loading={isSubmitting}>
            {t("submit")}
          </Button>
        </div>
      </form>
    </AuthScreen>
  );
}

/** Step 2 — the code from the SMS. */
function AskForCode({
  resetId,
  phone,
  onResent,
  onVerified,
  onStartAgain,
}: {
  resetId: string;
  phone: string;
  onResent: (resetId: string) => void;
  onVerified: (resetToken: string) => void;
  onStartAgain: () => void;
}) {
  const t = useTranslations("auth.forgot");
  const tv = useTranslations("auth.validation");
  const errorMessage = useErrorMessage();
  const [otp, setOtp] = useState("");
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [resendIn, setResendIn] = useState(RESEND_AFTER_SECONDS);

  useEffect(() => {
    if (resendIn <= 0) return;
    const timer = setTimeout(() => setResendIn((seconds) => seconds - 1), 1000);
    return () => clearTimeout(timer);
  }, [resendIn]);

  async function verify() {
    if (otp.length < 4) {
      setError(tv("required"));
      return;
    }
    setBusy(true);
    setError(undefined);
    try {
      const verified = await unwrap(
        api.POST("/api/v1/auth/password-reset/verify", { body: { reset_id: resetId, otp } }),
      );
      onVerified(verified.reset_token);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function resend() {
    setBusy(true);
    setError(undefined);
    try {
      const started = await unwrap(
        api.POST("/api/v1/auth/password-reset/request", {
          body: { phone: normalizePhone(phone) ?? phone },
        }),
      );
      onResent(started.reset_id);
      setOtp("");
      setResendIn(RESEND_AFTER_SECONDS);
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthScreen
      backHref="/login"
      title={t("codeTitle")}
      subtitle={t("codeSubtitle", { phone: maskNumber(phone) })}
    >
      <form
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          void verify();
        }}
        className="flex flex-1 flex-col gap-5"
      >
        <OtpInput value={otp} onChange={setOtp} error={error} />
        <div className="mt-auto flex flex-col gap-2 pt-4">
          <Button type="submit" size="lg" block loading={busy}>
            {t("verify")}
          </Button>
          <Button
            type="button"
            variant="secondary"
            block
            disabled={busy || resendIn > 0}
            onClick={() => void resend()}
          >
            {resendIn > 0 ? t("resendIn", { seconds: resendIn }) : t("resend")}
          </Button>
          <Button type="button" variant="ghost" block onClick={onStartAgain}>
            {t("startAgain")}
          </Button>
        </div>
      </form>
    </AuthScreen>
  );
}

/** Step 3 — the new password.
 *
 *  A password rejected here keeps the code usable, so the user can try a better one without
 *  paying for a second SMS. That is why the API splits verify from complete. */
function AskForPassword({
  resetId,
  resetToken,
  onDone,
  onStartAgain,
}: {
  resetId: string;
  resetToken: string;
  onDone: () => void;
  onStartAgain: () => void;
}) {
  const t = useTranslations("auth.forgot");
  const tSet = useTranslations("auth.setPassword");
  const tv = useTranslations("auth.validation");
  const errorMessage = useErrorMessage();
  const locale = useLocale() as Locale;
  const router = useRouter();
  const setMe = useSetMe();
  const saveLocale = useSaveLocale();

  const schema = useMemo(
    () =>
      z
        .object({
          password: z.string().refine(passwordIsAcceptable, tv("passwordRules")),
          confirm: z.string(),
        })
        .refine((v) => v.password === v.confirm, { message: tv("mismatch"), path: ["confirm"] }),
    [tv],
  );
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { password: "", confirm: "" },
  });
  const { errors, isSubmitting } = form.formState;
  const [password, confirm] = useWatch({ control: form.control, name: ["password", "confirm"] });

  const onSubmit = form.handleSubmit(async (values) => {
    try {
      const user = await unwrap(
        api.POST("/api/v1/auth/password-reset/complete", {
          body: {
            reset_id: resetId,
            reset_token: resetToken,
            new_password: values.password,
          },
        }),
      );
      setMe(user);
      // The language used to reset becomes the remembered one (CLAUDE.md §6).
      saveLocale(locale);
      onDone();
      router.replace(homePathFor(user));
    } catch (error) {
      showApiError(error, form.setError, errorMessage(error), { new_password: "password" });
    }
  });

  return (
    <AuthScreen title={t("passwordTitle")} subtitle={t("passwordSubtitle")}>
      <form noValidate onSubmit={onSubmit} className="flex flex-1 flex-col gap-5">
        <TextField
          label={tSet("newPassword")}
          type="password"
          icon={Lock}
          autoComplete="new-password"
          error={errors.password?.message}
          {...form.register("password")}
        />
        <TextField
          label={tSet("confirm")}
          type="password"
          icon={Lock}
          autoComplete="new-password"
          error={errors.confirm?.message}
          {...form.register("confirm")}
        />
        <PasswordRules password={password} confirm={confirm} />
        <div className="mt-auto flex flex-col gap-2 pt-4">
          <FormAlert message={errors.root?.message} />
          <Button type="submit" size="lg" block icon={Check} loading={isSubmitting}>
            {t("submitPassword")}
          </Button>
          <Button type="button" variant="ghost" block onClick={onStartAgain}>
            {t("startAgain")}
          </Button>
        </div>
      </form>
    </AuthScreen>
  );
}

/** Step 4 — shown for the moment before the router lands on the user's home. */
function Done() {
  const t = useTranslations("auth.forgot");
  return (
    <AuthScreen title={t("doneTitle")}>
      <Card tone="calm" className="flex gap-2.5 p-3.5 text-[15px] text-teal-ink">
        <CircleCheck aria-hidden className="mt-0.5 size-5 shrink-0" />
        <span>{t("doneSubtitle")}</span>
      </Card>
    </AuthScreen>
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
      className={cx(
        "flex gap-2.5 p-3.5 text-[15px]",
        tone === "warm" ? "text-amber-ink" : "text-teal-ink",
      )}
    >
      <Icon aria-hidden className="mt-0.5 size-5 shrink-0" />
      <span>{children}</span>
    </Card>
  );
}

/** `01912345678` → `•••••••5678`: enough for the reader to recognise their own number without
 *  printing it in full on a screen someone else may be looking at. */
function maskNumber(phone: string): string {
  const digits = toLatinDigits(phone).replace(/\D/g, "");
  if (digits.length < 4) return phone;
  return `${"•".repeat(digits.length - 4)}${digits.slice(-4)}`;
}
