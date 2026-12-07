"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { LocalVideoTrack, Room } from "livekit-client";

/** One LiveKit call (COUNSELLING_SPEC §7.2-§7.3).
 *
 *  `livekit-client` is imported here, lazily, and this hook is only used on the call route, so
 *  no other page downloads it. Audio first: the microphone is on and the camera off when the
 *  call opens; video is capped at 360p and the subscriber's stream adapts to its connection.
 *  Nothing is recorded — the token grants no recording, and there is no data channel. */

export type CallStatus = "connecting" | "connected" | "reconnecting" | "ended" | "failed";
export type Quality = "excellent" | "good" | "poor" | "lost" | "unknown";
export type Facing = "user" | "environment";

export type CallState = {
  status: CallStatus;
  micOn: boolean;
  cameraOn: boolean;
  facing: Facing;
  /** The other side is in the room. */
  otherHere: boolean;
  otherCameraOn: boolean;
  quality: Quality;
  /** iOS and some Android browsers block sound until a tap; then this is true. */
  needsAudioTap: boolean;
  /** The camera or microphone was refused or is missing. */
  deviceError: boolean;
};

const INITIAL: CallState = {
  status: "connecting",
  micOn: true,
  cameraOn: false,
  facing: "user",
  otherHere: false,
  otherCameraOn: false,
  quality: "unknown",
  needsAudioTap: false,
  deviceError: false,
};

export function useCall(grant: { url: string; token: string } | null) {
  const [state, setState] = useState<CallState>(INITIAL);
  const room = useRef<Room | null>(null);
  const remoteVideo = useRef<HTMLVideoElement>(null);
  const localVideo = useRef<HTMLVideoElement>(null);
  const audioSink = useRef<HTMLDivElement>(null);
  const leaving = useRef(false);
  const patch = useCallback((next: Partial<CallState>) => setState((s) => ({ ...s, ...next })), []);

  useEffect(() => {
    if (!grant) return;
    let disposed = false;
    leaving.current = false;

    void (async () => {
      const lk = await import("livekit-client");
      if (disposed) return;
      const { RoomEvent, Track, VideoPresets } = lk;
      const current = new lk.Room({
        adaptiveStream: true,
        dynacast: true,
        videoCaptureDefaults: { resolution: VideoPresets.h360.resolution, facingMode: "user" },
        publishDefaults: {
          videoEncoding: VideoPresets.h360.encoding,
          // One-to-one on mobile data: one layer, not three.
          simulcast: false,
          dtx: true,
        },
      });
      room.current = current;

      const otherPresent = () => current.remoteParticipants.size > 0;
      const otherCamera = () =>
        [...current.remoteParticipants.values()].some((p) => p.isCameraEnabled);

      current
        .on(RoomEvent.TrackSubscribed, (track) => {
          if (track.kind === Track.Kind.Video && remoteVideo.current) {
            track.attach(remoteVideo.current);
          } else if (track.kind === Track.Kind.Audio && audioSink.current) {
            audioSink.current.appendChild(track.attach());
          }
          patch({ otherCameraOn: otherCamera() });
        })
        .on(RoomEvent.TrackUnsubscribed, (track) => {
          track.detach().forEach((element) => {
            if (element.parentElement === audioSink.current) element.remove();
          });
          patch({ otherCameraOn: otherCamera() });
        })
        .on(RoomEvent.TrackMuted, () => patch({ otherCameraOn: otherCamera() }))
        .on(RoomEvent.TrackUnmuted, () => patch({ otherCameraOn: otherCamera() }))
        .on(RoomEvent.ParticipantConnected, () => patch({ otherHere: true }))
        .on(RoomEvent.ParticipantDisconnected, () =>
          patch({ otherHere: otherPresent(), otherCameraOn: otherCamera() }),
        )
        .on(RoomEvent.ConnectionQualityChanged, (quality, participant) => {
          if (participant.identity === current.localParticipant.identity) {
            patch({ quality: quality as Quality });
          }
        })
        .on(RoomEvent.Reconnecting, () => patch({ status: "reconnecting" }))
        .on(RoomEvent.Reconnected, () => patch({ status: "connected" }))
        .on(RoomEvent.Disconnected, () => patch({ status: leaving.current ? "ended" : "failed" }))
        .on(RoomEvent.AudioPlaybackStatusChanged, () =>
          patch({ needsAudioTap: !current.canPlaybackAudio }),
        )
        .on(RoomEvent.MediaDevicesError, () => patch({ deviceError: true }))
        .on(RoomEvent.LocalTrackPublished, (publication) => {
          if (publication.track?.kind === Track.Kind.Video && localVideo.current) {
            publication.track.attach(localVideo.current);
          }
        });

      try {
        await current.connect(grant.url, grant.token);
      } catch {
        if (!disposed) patch({ status: "failed" });
        return;
      }
      if (disposed) {
        void current.disconnect();
        return;
      }
      patch({
        status: "connected",
        otherHere: otherPresent(),
        otherCameraOn: otherCamera(),
        needsAudioTap: !current.canPlaybackAudio,
      });
      try {
        await current.localParticipant.setMicrophoneEnabled(true);
      } catch {
        patch({ micOn: false, deviceError: true });
      }
    })();

    return () => {
      disposed = true;
      leaving.current = true;
      void room.current?.disconnect();
      room.current = null;
    };
  }, [grant, patch]);

  const toggleMic = useCallback(async () => {
    const participant = room.current?.localParticipant;
    if (!participant) return;
    const next = !participant.isMicrophoneEnabled;
    try {
      await participant.setMicrophoneEnabled(next);
      patch({ micOn: next });
    } catch {
      patch({ deviceError: true });
    }
  }, [patch]);

  const toggleCamera = useCallback(async () => {
    const participant = room.current?.localParticipant;
    if (!participant) return;
    const next = !participant.isCameraEnabled;
    try {
      await participant.setCameraEnabled(next, { facingMode: state.facing });
      patch({ cameraOn: next });
    } catch {
      patch({ cameraOn: false, deviceError: true });
    }
  }, [patch, state.facing]);

  const switchCamera = useCallback(async () => {
    const lk = await import("livekit-client");
    const publication = room.current?.localParticipant.getTrackPublication(lk.Track.Source.Camera);
    const track = publication?.track as LocalVideoTrack | undefined;
    if (!track) return;
    const facing: Facing = state.facing === "user" ? "environment" : "user";
    try {
      await track.restartTrack({ facingMode: facing });
      patch({ facing });
    } catch {
      patch({ deviceError: true });
    }
  }, [patch, state.facing]);

  const startAudio = useCallback(async () => {
    await room.current?.startAudio();
    patch({ needsAudioTap: false });
  }, [patch]);

  const leave = useCallback(async () => {
    leaving.current = true;
    await room.current?.disconnect();
    patch({ status: "ended" });
  }, [patch]);

  return {
    state,
    remoteVideo,
    localVideo,
    audioSink,
    toggleMic,
    toggleCamera,
    switchCamera,
    startAudio,
    leave,
  };
}
