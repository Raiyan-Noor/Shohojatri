// Client-side mirrors of the API's checks (apps/api/app/core/security.py), so forms can say
// what's wrong before submitting. The API stays the authority.

export const PASSWORD_MIN_LENGTH = 8;

export function passwordChecks(password: string) {
  return { minLength: password.length >= PASSWORD_MIN_LENGTH, digit: /\d/.test(password) };
}

export function passwordIsAcceptable(password: string): boolean {
  const checks = passwordChecks(password);
  return checks.minLength && checks.digit;
}

const BN_DIGITS = "০১২৩৪৫৬৭৮৯";

/** Bangla digits ০-৯ → Latin. Parents type on a Bangla keypad, and an SMS code pasted from a
 *  Bangla phone can carry them, but the API takes Latin digits only. */
export function toLatinDigits(value: string): string {
  return value.replace(/[০-৯]/g, (d) => String(BN_DIGITS.indexOf(d)));
}

/** Bangladeshi mobile number in any common form (Bangla digits too) → +8801XXXXXXXXX. */
export function normalizePhone(value: string): string | null {
  const match = /^(?:\+?880|0)?(1[3-9]\d{8})$/.exec(toLatinDigits(value).replace(/[\s\-()]/g, ""));
  return match ? `+880${match[1]}` : null;
}

/** Whether AppLink can reach the number: Shohojatri's app is registered for Banglalink alone
 *  (019/014), matching `applink/phone.py`'s `is_banglalink`. Takes a normalised +880 number. */
export function isBanglalink(phone: string): boolean {
  return /^\+880(19|14)\d{8}$/.test(phone);
}

/** +8801712345678 → 01712-345678, in Bangla digits for bn. */
export function formatPhone(phone: string, locale: string): string {
  const local = phone.replace(/^\+880/, "0");
  const formatted = local.length === 11 ? `${local.slice(0, 5)}-${local.slice(5)}` : local;
  return locale === "bn" ? formatted.replace(/\d/g, (d) => BN_DIGITS[Number(d)]) : formatted;
}
