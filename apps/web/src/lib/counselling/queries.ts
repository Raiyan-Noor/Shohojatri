"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { useClientConfig } from "@/lib/app/client-config";

export type Booking = components["schemas"]["BookingOut"];
export type BookingTerms = components["schemas"]["BookingTerms"];
export type CounsellorCard = components["schemas"]["CounsellorCard"];
export type Credit = components["schemas"]["CreditOut"];
export type SessionBrief = components["schemas"]["SessionBriefOut"];
export type CounsellorProfile = components["schemas"]["CounsellorProfileOut"];
export type AvailabilityBlock = components["schemas"]["AvailabilityBlock"];
export type TimeOff = components["schemas"]["TimeOffIn"];
export type CreateBookingBody = components["schemas"]["CreateBookingRequest"];
export type LogVisibility = components["schemas"]["AddToTimelineRequest"]["visibility"];

export const BOOKINGS_KEY = ["counselling", "bookings"] as const;
export const bookingKey = (id: number) => [...BOOKINGS_KEY, id] as const;
const COUNSELLORS_KEY = ["counselling", "counsellors"] as const;
const CREDITS_KEY = ["counselling", "credits"] as const;
const PROFILE_KEY = ["counselling", "me", "profile"] as const;
const AVAILABILITY_KEY = ["counselling", "me", "availability"] as const;
const TIME_OFF_KEY = ["counselling", "me", "time-off"] as const;

const path = (bookingId: number) => ({ params: { path: { booking_id: bookingId } } });

/** Whether counselling is offered at all: hidden without LiveKit (COUNSELLING_SPEC §7.1).
 *  False while loading, so nothing flashes and then disappears. */
export function useCounsellingAvailable(): boolean {
  return useClientConfig().data?.counselling_available === true;
}

export function useCounsellors() {
  return useQuery({
    queryKey: COUNSELLORS_KEY,
    queryFn: () => unwrap(api.GET("/api/v1/counselling/counsellors")),
  });
}

export function useSlots(counsellorId: number) {
  return useQuery({
    queryKey: [...COUNSELLORS_KEY, counsellorId, "slots"],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/counselling/counsellors/{counsellor_id}/slots", {
          params: { path: { counsellor_id: counsellorId } },
        }),
      ),
    // Someone else may take a slot while this one is chosen; a fresh list on return is cheap.
    refetchInterval: 60_000,
  });
}

export function useTerms(counsellorId: number) {
  return useQuery({
    queryKey: [...COUNSELLORS_KEY, counsellorId, "terms"],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/counselling/counsellors/{counsellor_id}/terms", {
          params: { path: { counsellor_id: counsellorId } },
        }),
      ),
  });
}

export function useBookings(enabled = true) {
  return useQuery({
    queryKey: BOOKINGS_KEY,
    queryFn: () => unwrap(api.GET("/api/v1/counselling/bookings")),
    enabled,
    refetchInterval: 60_000,
  });
}

/** One booking. Polled faster while a payment is settling, so "held" turns into "confirmed"
 *  (or "expired") without a reload. */
export function useBooking(bookingId: number) {
  return useQuery({
    queryKey: bookingKey(bookingId),
    queryFn: () => unwrap(api.GET("/api/v1/counselling/bookings/{booking_id}", path(bookingId))),
    refetchInterval: (query) => (query.state.data?.state === "held" ? 4_000 : 60_000),
    retry: false,
  });
}

export function useCredits(enabled = true) {
  return useQuery({
    queryKey: CREDITS_KEY,
    queryFn: () => unwrap(api.GET("/api/v1/counselling/credits")),
    enabled,
  });
}

function useStoreBooking() {
  const queryClient = useQueryClient();
  return (booking: Booking) => {
    queryClient.setQueryData(bookingKey(booking.id), booking);
    void queryClient.invalidateQueries({ queryKey: BOOKINGS_KEY, exact: true });
    void queryClient.invalidateQueries({ queryKey: CREDITS_KEY });
    void queryClient.invalidateQueries({ queryKey: COUNSELLORS_KEY });
  };
}

export function useCreateBooking() {
  const store = useStoreBooking();
  return useMutation({
    mutationFn: (body: CreateBookingBody) =>
      unwrap(api.POST("/api/v1/counselling/bookings", { body })),
    onSuccess: (created) => store(created.booking),
  });
}

export function useVerifyCharge() {
  return useMutation({
    mutationFn: ({ chargeId, otp }: { chargeId: number; otp: string }) =>
      unwrap(
        api.POST("/api/v1/payments/{charge_id}/verify", {
          params: { path: { charge_id: chargeId } },
          body: { otp },
        }),
      ),
  });
}

export function useCancelBooking(bookingId: number) {
  const store = useStoreBooking();
  return useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/v1/counselling/bookings/{booking_id}/cancel", path(bookingId))),
    onSuccess: store,
  });
}

/** A join token is minted per attempt and never cached: it is only good inside the window. */
export function useJoinCall(bookingId: number) {
  return useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/v1/counselling/bookings/{booking_id}/join", path(bookingId))),
  });
}

export function useReportProblem(bookingId: number) {
  const store = useStoreBooking();
  return useMutation({
    mutationFn: (text: string) =>
      unwrap(
        api.POST("/api/v1/counselling/bookings/{booking_id}/report-problem", {
          ...path(bookingId),
          body: { text },
        }),
      ),
    onSuccess: store,
  });
}

export function useCorrectOutcome(bookingId: number) {
  const store = useStoreBooking();
  return useMutation({
    mutationFn: (outcome: "completed" | "interrupted") =>
      unwrap(
        api.POST("/api/v1/counselling/bookings/{booking_id}/correct", {
          ...path(bookingId),
          body: { outcome },
        }),
      ),
    onSuccess: store,
  });
}

export function useSessionBrief(bookingId: number, enabled: boolean) {
  return useQuery({
    queryKey: [...bookingKey(bookingId), "brief"],
    queryFn: () =>
      unwrap(api.GET("/api/v1/counselling/bookings/{booking_id}/brief", path(bookingId))),
    enabled,
    retry: false,
    staleTime: Infinity,
  });
}

export function useSaveNote(bookingId: number) {
  const store = useStoreBooking();
  return useMutation({
    mutationFn: (text: string) =>
      unwrap(
        api.PUT("/api/v1/counselling/bookings/{booking_id}/note", {
          ...path(bookingId),
          body: { text },
        }),
      ),
    onSuccess: store,
  });
}

export function useAddNoteToTimeline(bookingId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (visibility: LogVisibility) =>
      unwrap(
        api.POST("/api/v1/counselling/bookings/{booking_id}/note/add-to-timeline", {
          ...path(bookingId),
          body: { visibility },
        }),
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: bookingKey(bookingId) });
      void queryClient.invalidateQueries({ queryKey: ["logs"] });
    },
  });
}

// --- the counsellor's own settings ------------------------------------------------------------

export function useCounsellorProfile() {
  return useQuery({
    queryKey: PROFILE_KEY,
    queryFn: () => unwrap(api.GET("/api/v1/counselling/me/profile")),
  });
}

export function useSaveCounsellorProfile() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: components["schemas"]["UpdateCounsellorProfile"]) =>
      unwrap(api.PUT("/api/v1/counselling/me/profile", { body })),
    onSuccess: (profile) => queryClient.setQueryData(PROFILE_KEY, profile),
  });
}

export function useAvailability() {
  return useQuery({
    queryKey: AVAILABILITY_KEY,
    queryFn: () => unwrap(api.GET("/api/v1/counselling/me/availability")),
  });
}

export function useSaveAvailability() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: AvailabilityBlock[]) =>
      unwrap(api.PUT("/api/v1/counselling/me/availability", { body })),
    onSuccess: (blocks) => queryClient.setQueryData(AVAILABILITY_KEY, blocks),
  });
}

export function useTimeOff() {
  return useQuery({
    queryKey: TIME_OFF_KEY,
    queryFn: () => unwrap(api.GET("/api/v1/counselling/me/time-off")),
  });
}

export function useSaveTimeOff() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: TimeOff[]) => unwrap(api.PUT("/api/v1/counselling/me/time-off", { body })),
    onSuccess: (rows) => queryClient.setQueryData(TIME_OFF_KEY, rows),
  });
}
