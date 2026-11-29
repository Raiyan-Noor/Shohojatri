"use client";

import { KeyRound } from "lucide-react";
import { useTranslations } from "next-intl";
import type { Ref } from "react";

import { TextField } from "@/components/ui/text-field";
import { toLatinDigits } from "@/lib/auth/rules";

/** The SMS code field. Numeric keypad, and `one-time-code` so Android's SMS Retriever can fill
 *  it in without asking for permission to read messages.
 *
 *  AppLink does not document the code's length — it is confirmed when the app is approved — so
 *  this accepts 4 to 8 digits rather than hard-coding six, matching the API's own bound. */
export function OtpInput({
  value,
  onChange,
  error,
  ref,
}: {
  value: string;
  onChange: (value: string) => void;
  error?: string;
  ref?: Ref<HTMLInputElement>;
}) {
  const t = useTranslations("auth.forgot");

  return (
    <TextField
      ref={ref}
      label={t("codeLabel")}
      icon={KeyRound}
      value={value}
      onChange={(event) =>
        onChange(toLatinDigits(event.target.value).replace(/\D/g, "").slice(0, 8))
      }
      inputMode="numeric"
      autoComplete="one-time-code"
      // Wide tracking makes a typed code easy to check against the SMS.
      className="[&_input]:tracking-[0.3em]"
      error={error}
    />
  );
}
