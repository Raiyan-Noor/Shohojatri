"use client";

// Sends each game's video in the background (SCREENING_SPEC §4.10), so the parent moves on to
// the next game while it goes. A video never holds up the games: the measurements were already
// uploaded, and a clip that fails can be sent again or left out from the submit step.
//
// Three steps per clip: announce it to the API (which answers with a presigned URL for exactly
// this size and type), PUT the bytes straight to the bucket, then ask the API to confirm. Held
// in memory only — a reload forgets a clip that hadn't gone yet, and the submit step says so.

import { useCallback, useSyncExternalStore } from "react";

import { api, ApiRequestError, unwrap } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import type { Clip } from "@/lib/cv/clip-recorder";

export type ClipTask = components["schemas"]["ReviewClip"]["task"];

/** The games that are filmed (mirrors CLIP_TASKS in apps/api/app/core/clips.py). */
export const CLIP_TASKS: readonly ClipTask[] = [
  "rtn",
  "joint_attention",
  "imitation",
  "gaze_preference",
  "free_play",
];

export type ClipUpload = {
  task: ClipTask;
  state: "sending" | "sent" | "failed";
  /** Bumped on every attempt, so a late answer from an older attempt is ignored. */
  attempt: number;
};

type Entry = ClipUpload & { clip: Clip; onSent?: () => void };

const uploads = new Map<number, Map<string, Entry>>();
const listeners = new Set<() => void>();
const snapshots = new Map<number, ClipUpload[]>();
const EMPTY: ClipUpload[] = [];

function changed(screeningId: number) {
  snapshots.delete(screeningId);
  listeners.forEach((listener) => listener());
}

function entries(screeningId: number): Map<string, Entry> {
  let map = uploads.get(screeningId);
  if (!map) {
    map = new Map();
    uploads.set(screeningId, map);
  }
  return map;
}

async function put(url: string, headers: Record<string, string>, blob: Blob) {
  const response = await fetch(url, { method: "PUT", headers, body: blob });
  if (!response.ok) throw new ApiRequestError(response.status, null);
}

async function run(screeningId: number, entry: Entry) {
  const { task, clip, attempt } = entry;
  const current = () => uploads.get(screeningId)?.get(task)?.attempt === attempt;
  try {
    const started = await unwrap(
      api.POST("/api/v1/screenings/{screening_id}/tasks/{task}/clip", {
        params: { path: { screening_id: screeningId, task } },
        body: {
          content_type: clip.contentType,
          size_bytes: clip.blob.size,
          duration_ms: clip.durationMs,
          offset_ms: clip.offsetMs,
        },
      }),
    );
    await put(started.upload_url, started.headers, clip.blob);
    await unwrap(
      api.POST("/api/v1/screenings/{screening_id}/clips/{clip_id}/complete", {
        params: { path: { screening_id: screeningId, clip_id: started.clip_id } },
      }),
    );
    if (!current()) return;
    entry.state = "sent";
    entry.onSent?.();
  } catch (error) {
    if (!current()) return;
    console.warn("[clip] upload failed", task, error);
    entry.state = "failed";
  }
  changed(screeningId);
}

/** Starts sending a game's video. A newer video of the same game replaces an older one. */
export function sendClip(
  screeningId: number,
  task: ClipTask,
  clip: Clip,
  onSent?: () => void,
): void {
  const map = entries(screeningId);
  const attempt = (map.get(task)?.attempt ?? 0) + 1;
  const entry: Entry = { task, clip, state: "sending", attempt, onSent };
  map.set(task, entry);
  changed(screeningId);
  void run(screeningId, entry);
}

export function retryClip(screeningId: number, task: ClipTask): void {
  const entry = uploads.get(screeningId)?.get(task);
  if (entry) sendClip(screeningId, task, entry.clip, entry.onSent);
}

/** Forgets every video of this screening (the parent said no to video, or sent without them).
 *  Uploads already under way finish on the server but are ignored here. */
export function forgetClips(screeningId: number, tasks?: readonly string[]): void {
  const map = uploads.get(screeningId);
  if (!map) return;
  for (const task of tasks ?? [...map.keys()]) map.delete(task);
  changed(screeningId);
}

function snapshot(screeningId: number): ClipUpload[] {
  let list = snapshots.get(screeningId);
  if (!list) {
    const map = uploads.get(screeningId);
    list = map
      ? [...map.values()].map(({ task, state, attempt }) => ({ task, state, attempt }))
      : EMPTY;
    snapshots.set(screeningId, list);
  }
  return list;
}

/** This screening's videos still in this tab: sending, sent or failed. */
export function useClipUploads(screeningId: number): ClipUpload[] {
  const subscribe = useCallback((notify: () => void) => {
    listeners.add(notify);
    return () => listeners.delete(notify);
  }, []);
  return useSyncExternalStore(
    subscribe,
    () => snapshot(screeningId),
    () => EMPTY,
  );
}
