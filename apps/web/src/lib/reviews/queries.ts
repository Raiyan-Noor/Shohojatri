"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

type ApproveBody = components["schemas"]["ApproveRequest"];
type RetakeBody = components["schemas"]["RetakeRequest"];
type DraftBody = components["schemas"]["SaveDraftRequest"];

export const QUEUE_KEY = ["reviews", "queue"] as const;
export const MINE_KEY = ["reviews", "mine"] as const;
export const reviewKey = (reviewId: number) => ["reviews", reviewId] as const;

/** The shared queue, oldest first. Polled, because a reviewer leaves this page open. */
export function useReviewQueue(enabled = true) {
  return useQuery({
    queryKey: QUEUE_KEY,
    queryFn: () => unwrap(api.GET("/api/v1/reviews/queue")),
    enabled,
    refetchInterval: 60_000,
    retry: false,
  });
}

export function useMyReviews(enabled = true) {
  return useQuery({
    queryKey: MINE_KEY,
    queryFn: () => unwrap(api.GET("/api/v1/reviews/mine")),
    enabled,
    retry: false,
  });
}

/** The games' videos (§4.10). The URLs expire after half an hour; a player that fails after
 *  that offers a reload, rather than a timer swapping the source mid-watch. */
export function useReviewClips(reviewId: number) {
  return useQuery({
    queryKey: [...reviewKey(reviewId), "clips"],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/reviews/{review_id}/clips", { params: { path: { review_id: reviewId } } }),
      ),
    staleTime: 20 * 60_000,
    refetchOnWindowFocus: false,
    retry: false,
  });
}

export function useReview(reviewId: number) {
  return useQuery({
    queryKey: reviewKey(reviewId),
    queryFn: () =>
      unwrap(api.GET("/api/v1/reviews/{review_id}", { params: { path: { review_id: reviewId } } })),
    retry: false,
  });
}

function useStoreReview() {
  const queryClient = useQueryClient();
  return (draft: { id: number }) => {
    queryClient.setQueryData(reviewKey(draft.id), draft);
    void queryClient.invalidateQueries({ queryKey: QUEUE_KEY });
    void queryClient.invalidateQueries({ queryKey: MINE_KEY });
  };
}

/** Claiming is a race: exactly one reviewer wins, the loser gets 409 `review_already_claimed`
 *  and the queue refreshes under them. */
export function useClaimReview() {
  const store = useStoreReview();
  return useMutation({
    mutationFn: (reviewId: number) =>
      unwrap(
        api.POST("/api/v1/reviews/{review_id}/claim", {
          params: { path: { review_id: reviewId } },
        }),
      ),
    onSuccess: store,
  });
}

export function useReleaseReview(reviewId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/reviews/{review_id}/release", {
          params: { path: { review_id: reviewId } },
        }),
      ),
    onSuccess: () => {
      queryClient.removeQueries({ queryKey: reviewKey(reviewId) });
      void queryClient.invalidateQueries({ queryKey: QUEUE_KEY });
      void queryClient.invalidateQueries({ queryKey: MINE_KEY });
    },
  });
}

/** Autosave. Debounced by the caller; the server validates nothing as final here. */
export function useSaveDraft(reviewId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: DraftBody) =>
      unwrap(
        api.PUT("/api/v1/reviews/{review_id}/draft", {
          params: { path: { review_id: reviewId } },
          body,
        }),
      ),
    onSuccess: (draft) => queryClient.setQueryData(reviewKey(reviewId), draft),
  });
}

export function useApproveReview(reviewId: number) {
  const store = useStoreReview();
  return useMutation({
    mutationFn: (body: ApproveBody) =>
      unwrap(
        api.POST("/api/v1/reviews/{review_id}/approve", {
          params: { path: { review_id: reviewId } },
          body,
        }),
      ),
    onSuccess: store,
  });
}

export function useRequestRetake(reviewId: number) {
  const store = useStoreReview();
  return useMutation({
    mutationFn: (body: RetakeBody) =>
      unwrap(
        api.POST("/api/v1/reviews/{review_id}/retake", {
          params: { path: { review_id: reviewId } },
          body,
        }),
      ),
    onSuccess: store,
  });
}

/** Taking the report back. A parent must see a withdrawal, never a silent change. */
export function useWithdrawReview(reviewId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (reason: string) =>
      unwrap(
        api.POST("/api/v1/reviews/{review_id}/withdraw", {
          params: { path: { review_id: reviewId } },
          body: { reason },
        }),
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: reviewKey(reviewId) });
      void queryClient.invalidateQueries({ queryKey: MINE_KEY });
    },
  });
}

export function usePanelStats(enabled = true) {
  return useQuery({
    queryKey: ["admin", "panel"],
    queryFn: () => unwrap(api.GET("/api/v1/admin/panel")),
    enabled,
    retry: false,
  });
}
