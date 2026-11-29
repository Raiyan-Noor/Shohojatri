"use client";

import { useClientConfig } from "@/lib/app/client-config";

/** Where links and QR codes should point: the API's PUBLIC_WEB_URL in production, so a link
 *  made on a preview deployment still opens the real site; this origin in development. */
export function useWebOrigin(): string {
  const config = useClientConfig();
  // Links are only built in the browser, but a server render must not crash on `window`.
  const own = typeof window === "undefined" ? "" : window.location.origin;
  return config.data?.public_web_url ?? own;
}
