/** In-app browsers (COUNSELLING_SPEC §7.3). Pure, so `pnpm test:cv` covers it.
 *
 *  Facebook's and Messenger's built-in browsers often refuse the camera and microphone without
 *  asking, which a parent would read as "the call is broken". Pre-join spots them and offers
 *  Chrome instead. */

const IN_APP = [
  { name: "messenger", pattern: /\bMessenger\b|FB_IAB\/MESSENGER|\bOrca-Android\b/i },
  { name: "facebook", pattern: /\bFBAN\/|\bFBAV\/|\bFB_IAB\b|\bFBIOS\b/i },
  { name: "instagram", pattern: /\bInstagram\b/i },
  { name: "other", pattern: /\bLine\/|\bMicroMessenger\b|\bimo\b|; wv\)/i },
] as const;

export type InAppBrowser = (typeof IN_APP)[number]["name"];

export function inAppBrowser(userAgent: string): InAppBrowser | null {
  return IN_APP.find(({ pattern }) => pattern.test(userAgent))?.name ?? null;
}

export function isAndroid(userAgent: string): boolean {
  return /\bAndroid\b/i.test(userAgent);
}

/** An Android intent that opens this same page in Chrome. iOS has no equivalent: there the
 *  parent copies the link instead. */
export function chromeIntentUrl(href: string): string {
  const url = new URL(href);
  return `intent://${url.host}${url.pathname}${url.search}#Intent;scheme=${url.protocol.replace(":", "")};package=com.android.chrome;end`;
}
