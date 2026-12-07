"use client";

import { useEffect, useRef, useState } from "react";

/** Pre-join checks (COUNSELLING_SPEC §7.3): is the microphone picking anything up, and can the
 *  parent hear sound from this phone. Nothing is recorded or sent; the stream is closed when
 *  the check unmounts, before the call opens its own. */

export type MicCheck =
  | { status: "idle" | "asking" }
  | { status: "denied" | "unavailable" }
  | { status: "on"; level: number };

/** Live input level 0..1 while `enabled`. */
export function useMicCheck(enabled: boolean): MicCheck {
  const [check, setCheck] = useState<MicCheck>({ status: "idle" });
  const frame = useRef<number | null>(null);

  useEffect(() => {
    if (!enabled) return;
    let stream: MediaStream | null = null;
    let context: AudioContext | null = null;
    let cancelled = false;

    void (async () => {
      if (!navigator.mediaDevices?.getUserMedia) {
        setCheck({ status: "unavailable" });
        return;
      }
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      } catch (error) {
        const denied = error instanceof DOMException && error.name === "NotAllowedError";
        if (!cancelled) setCheck({ status: denied ? "denied" : "unavailable" });
        return;
      }
      if (cancelled) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      context = new AudioContext();
      const analyser = context.createAnalyser();
      analyser.fftSize = 512;
      context.createMediaStreamSource(stream).connect(analyser);
      const samples = new Uint8Array(analyser.fftSize);
      const tick = () => {
        analyser.getByteTimeDomainData(samples);
        let peak = 0;
        for (const sample of samples) peak = Math.max(peak, Math.abs(sample - 128));
        // Speech peaks well above a quiet room; scale so normal talking fills most of the bar.
        setCheck({ status: "on", level: Math.min(peak / 64, 1) });
        frame.current = requestAnimationFrame(tick);
      };
      tick();
    })();

    return () => {
      cancelled = true;
      if (frame.current !== null) cancelAnimationFrame(frame.current);
      stream?.getTracks().forEach((track) => track.stop());
      void context?.close();
    };
  }, [enabled]);

  // Until the browser answers, a check that has started is waiting for permission.
  return enabled && check.status === "idle" ? { status: "asking" } : check;
}

/** A short, gentle two-note chime through the speaker, so the parent knows they will hear. */
export function playTestTone(): void {
  const context = new AudioContext();
  const gain = context.createGain();
  gain.connect(context.destination);
  [523.25, 659.25].forEach((frequency, index) => {
    const start = context.currentTime + index * 0.35;
    const tone = context.createOscillator();
    tone.type = "sine";
    tone.frequency.value = frequency;
    tone.connect(gain);
    gain.gain.setValueAtTime(0.0001, start);
    gain.gain.exponentialRampToValueAtTime(0.25, start + 0.03);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.3);
    tone.start(start);
    tone.stop(start + 0.32);
  });
  window.setTimeout(() => void context.close(), 1_200);
}

/** What the call costs in mobile data, from §7.3's figures for 20 minutes: about 10 MB of
 *  audio, 100-150 MB with video. */
export function dataUse(minutes: number): {
  audioMb: number;
  videoMinMb: number;
  videoMaxMb: number;
} {
  const per20 = minutes / 20;
  return {
    audioMb: Math.round(10 * per20),
    videoMinMb: Math.round(100 * per20),
    videoMaxMb: Math.round(150 * per20),
  };
}
