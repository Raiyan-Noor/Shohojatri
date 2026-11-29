import { Circle, CircleCheck } from "lucide-react";
import { useTranslations } from "next-intl";

import { passwordChecks } from "@/lib/auth/rules";
import { cx } from "@/lib/cx";

/** The live "at least 8 characters / one number / both match" checklist.
 *
 *  Shared by the first-login screen and the forgotten-password reset, so the two never drift.
 *  The strings live under `auth.setPassword.rules` because that is where they were written. */
export function PasswordRules({ password, confirm }: { password: string; confirm: string }) {
  const t = useTranslations("auth.setPassword");
  const checks = passwordChecks(password);
  const rules = [
    { key: "minLength", met: checks.minLength },
    { key: "digit", met: checks.digit },
    { key: "match", met: password.length > 0 && password === confirm },
  ] as const;

  return (
    <ul aria-label={t("rulesLabel")} className="m-0 flex list-none flex-col gap-2 p-0">
      {rules.map(({ key, met }) => (
        <li
          key={key}
          className={cx(
            "flex items-center gap-2.5 text-[15px]",
            met ? "text-leaf-ink" : "text-text-2",
          )}
        >
          {met ? (
            <CircleCheck aria-hidden className="size-5" />
          ) : (
            <Circle aria-hidden className="size-5" />
          )}
          <span>{t(`rules.${key}`)}</span>
          <span className="sr-only">{met ? t("ruleMet") : t("ruleNotMet")}</span>
        </li>
      ))}
    </ul>
  );
}
