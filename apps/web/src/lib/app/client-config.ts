"use client";

import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

type ClientConfig = components["schemas"]["ClientConfig"];

/** The API's public settings. Cached for the session: none of it changes while the app is open. */
export function useClientConfig() {
  return useQuery({
    queryKey: ["client-config"],
    queryFn: () => unwrap(api.GET("/api/v1/client-config")),
    staleTime: Infinity,
  });
}

/** Whether a reset code can be sent at all (AppLink configured on the API).
 *
 *  False on a deploy without credentials, where the login screen keeps its "contact the team"
 *  help text rather than offering a reset that would only fail. Treated as false while loading,
 *  so the screen never flashes a link that then disappears. */
export function useOtpAvailable(): boolean {
  return useClientConfig().data?.otp_available === true;
}

/** Whether campaign messages can go out by SMS as well as in the app. */
export function useSmsAvailable(): boolean {
  return useClientConfig().data?.sms_available === true;
}

export type { ClientConfig };
