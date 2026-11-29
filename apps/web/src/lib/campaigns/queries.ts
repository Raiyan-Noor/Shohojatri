"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type Campaign = components["schemas"]["CampaignOut"];
export type CampaignDetail = components["schemas"]["CampaignDetail"];
export type CampaignPreview = components["schemas"]["CampaignPreview"];
export type Reach = components["schemas"]["ReachOut"];
export type SmsCost = components["schemas"]["SmsCost"];
export type CreateCampaign = components["schemas"]["CreateCampaignRequest"];
export type UpdateCampaign = components["schemas"]["UpdateCampaignRequest"];
export type BatchResult = components["schemas"]["BatchOut"];

export const CAMPAIGNS_KEY = ["admin", "campaigns"] as const;
export const campaignKey = (id: number) => [...CAMPAIGNS_KEY, id] as const;

export function useCampaigns() {
  return useQuery({
    queryKey: CAMPAIGNS_KEY,
    queryFn: () => unwrap(api.GET("/api/v1/admin/campaigns")),
  });
}

export function useCampaign(id: number) {
  return useQuery({
    queryKey: campaignKey(id),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/admin/campaigns/{campaign_id}", {
          params: { path: { campaign_id: id } },
        }),
      ),
  });
}

export function useCreateCampaign() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: CreateCampaign) => unwrap(api.POST("/api/v1/admin/campaigns", { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: CAMPAIGNS_KEY }),
  });
}

export function useUpdateCampaign(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: UpdateCampaign) =>
      unwrap(
        api.PATCH("/api/v1/admin/campaigns/{campaign_id}", {
          params: { path: { campaign_id: id } },
          body,
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: CAMPAIGNS_KEY }),
  });
}

export function useDeleteCampaign(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.DELETE("/api/v1/admin/campaigns/{campaign_id}", {
          params: { path: { campaign_id: id } },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: CAMPAIGNS_KEY }),
  });
}

/** A dry run: resolves the audience and the cost without sending or storing anything. */
export function usePreviewCampaign(id: number) {
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/admin/campaigns/{campaign_id}/preview", {
          params: { path: { campaign_id: id } },
        }),
      ),
  });
}

export function useSendCampaign(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/admin/campaigns/{campaign_id}/send", {
          params: { path: { campaign_id: id } },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: CAMPAIGNS_KEY }),
  });
}

/** One paced batch of SMS. The caller loops until `remaining` is 0 — there is no scheduler,
 *  and a resumable batch survives the API sleeping (COMPANION_SPEC §17.5). */
export function useSendSmsBatch(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/admin/campaigns/{campaign_id}/send-sms-batch", {
          params: { path: { campaign_id: id } },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: CAMPAIGNS_KEY }),
  });
}

export function useCancelCampaign(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/admin/campaigns/{campaign_id}/cancel", {
          params: { path: { campaign_id: id } },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: CAMPAIGNS_KEY }),
  });
}
