"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import { apiFetch } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { readEvents, streamError } from "@/lib/api/sse";

export type BriefTurn = components["schemas"]["BriefChatTurn"];
type Locale = components["schemas"]["Locale"];

// The API takes this many earlier messages with each question.
const HISTORY = 12;

// Not under the booking's key: refreshing a booking must never wipe the conversation.
const conversationKey = (bookingId: number) => ["counselling", "brief-chat", bookingId] as const;

/**
 * The counsellor's conversation with Shohojatri AI about one brief (COUNSELLING_SPEC §6.1).
 * The server keeps none of it, so it lives here, in memory: it survives moving between the
 * session page and the call, and is gone on reload.
 */
export function useBriefConversation(bookingId: number) {
  const queryClient = useQueryClient();
  const key = conversationKey(bookingId);
  const turns =
    useQuery({
      queryKey: key,
      queryFn: () => queryClient.getQueryData<BriefTurn[]>(key) ?? [],
      staleTime: Infinity,
      gcTime: Infinity,
    }).data ?? [];
  const append = useCallback(
    (...more: BriefTurn[]) =>
      queryClient.setQueryData<BriefTurn[]>(conversationKey(bookingId), (old = []) => [
        ...old,
        ...more,
      ]),
    [queryClient, bookingId],
  );
  return { turns, append };
}

/** Asks one question, streaming the reply into `onText`. Throws ApiRequestError, in the API's
 *  error shape when there is one, if the question is refused or the reply breaks off. */
export async function askSessionBrief(
  bookingId: number,
  body: { message: string; locale: Locale; history: BriefTurn[] },
  onText: (text: string) => void,
  signal: AbortSignal,
): Promise<void> {
  const response = await apiFetch(`/api/v1/counselling/bookings/${bookingId}/brief/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ ...body, history: body.history.slice(-HISTORY) }),
    signal,
  });
  await readEvents(response, signal, (event) => {
    if (event.name === "delta") onText(String(event.data.text ?? ""));
    if (event.name === "error") throw streamError(response.status, event.data.message_key);
    return event.name === "done" ? true : undefined;
  });
}
