// Client-side mirror of apps/api/app/applink/text.py, so the composer can show the cost of a
// message as it is typed. The API stays the authority; this is display only.
//
// The point of it: Bangla is outside GSM-7, so a Bangla SMS is UCS-2 and holds **70 characters
// per segment, not 160**. Two short Bangla lines already cost three messages, and each is
// charged separately. Without a live count an admin cannot see that.

const GSM7_BASIC = new Set(
  "@£$¥èéùìòÇ\nØø\rÅå" +
    "Δ_ΦΓΛΩΠΨΣΘΞÆæßÉ" +
    " !\"#¤%&'()*+,-./0123456789:;<=>?" +
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§" +
    "¿abcdefghijklmnopqrstuvwxyzäöñüà",
);
// Escape-table characters cost two septets each.
const GSM7_EXTENDED = new Set("^{}\\[~]|€");

const GSM7_SINGLE = 160;
const GSM7_MULTI = 153;
const UCS2_SINGLE = 70;
const UCS2_MULTI = 67;

export type SmsEncoding = "gsm7" | "ucs2";

export function smsEncoding(text: string): SmsEncoding {
  for (const character of text) {
    if (!GSM7_BASIC.has(character) && !GSM7_EXTENDED.has(character)) return "ucs2";
  }
  return "gsm7";
}

/** Billable length: GSM-7 septets, or UTF-16 code units for UCS-2 (so an emoji counts as 2). */
export function smsLength(text: string): number {
  if (smsEncoding(text) === "gsm7") {
    let septets = 0;
    for (const character of text) septets += GSM7_EXTENDED.has(character) ? 2 : 1;
    return septets;
  }
  return text.length;
}

/** How many SMS this message is sent as, and its billable length. Empty is still one. */
export function smsSegments(text: string): {
  encoding: SmsEncoding;
  length: number;
  segments: number;
} {
  const encoding = smsEncoding(text);
  const length = smsLength(text);
  const [single, multi] =
    encoding === "gsm7" ? [GSM7_SINGLE, GSM7_MULTI] : [UCS2_SINGLE, UCS2_MULTI];
  // The last part may be short and is still charged in full.
  const segments = length <= single ? 1 : Math.ceil(length / multi);
  return { encoding, length, segments };
}
