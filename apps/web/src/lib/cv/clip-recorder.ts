// A short, small video of one game for the panel doctor (SCREENING_SPEC §4.10). Only made when
// the parent said yes to video for this screening, and only for the games in CLIP_TASKS.
//
// The camera's own 720p track keeps feeding MediaPipe untouched. The clip is drawn from the
// same <video> element onto a small canvas at 15 fps and encoded with the microphone's track:
// ~330 kbit/s, about 2.5 MB a minute, so a whole screening is ~15 MB on mobile data.

/** Long edge of the recorded picture. Enough to see a child's face turn; small enough to send. */
const LONG_EDGE = 480;
const FPS = 15;
const VIDEO_BITS = 300_000;
const AUDIO_BITS = 32_000;
/** Matches CLIP_MAX_SECONDS on the API (less a margin): recording stops by itself here. */
export const MAX_CLIP_MS = 190_000;

/** WebM first (Chrome, Android, Firefox), MP4 for Safari. */
const MIME_TYPES = [
  "video/webm;codecs=vp8,opus",
  "video/webm",
  "video/mp4;codecs=avc1,mp4a",
  "video/mp4",
] as const;

export type ClipType = "video/webm" | "video/mp4";

export type Clip = {
  blob: Blob;
  /** Without codecs: what the API signs the upload for. */
  contentType: ClipType;
  durationMs: number;
  /** When recording started, ms after the game's feature timeline started. */
  offsetMs: number;
};

function pickMime(): string | null {
  if (typeof MediaRecorder === "undefined") return null;
  if (
    typeof HTMLCanvasElement === "undefined" ||
    !("captureStream" in HTMLCanvasElement.prototype)
  ) {
    return null;
  }
  return MIME_TYPES.find((type) => MediaRecorder.isTypeSupported(type)) ?? null;
}

/** Whether this browser can make clips at all. Old iPhones can't: they send measurements only,
 *  and the parent is told so before they choose. */
export function canRecordClips(): boolean {
  return pickMime() !== null;
}

export class ClipRecorder {
  private readonly recorder: MediaRecorder;
  private readonly chunks: Blob[] = [];
  private readonly canvas: HTMLCanvasElement;
  private readonly stream: MediaStream;
  private readonly drawTimer: number;
  private readonly limitTimer: number;
  private readonly startedAt: number;
  private readonly stopped: Promise<void>;
  private readonly mime: string;

  private constructor(
    private readonly video: HTMLVideoElement,
    audio: MediaStreamTrack[],
    mime: string,
    /** performance.now() at the start of the game's feature timeline. */
    private readonly timelineStart: number,
  ) {
    this.mime = mime;
    this.canvas = document.createElement("canvas");
    this.sizeCanvas();
    const context = this.canvas.getContext("2d");
    const canvasStream = this.canvas.captureStream(FPS);
    this.stream = new MediaStream([...canvasStream.getVideoTracks(), ...audio]);
    // A timer, not requestAnimationFrame: it keeps drawing while the game's own animations run.
    this.drawTimer = window.setInterval(() => {
      this.sizeCanvas();
      if (context && this.video.readyState >= 2) {
        context.drawImage(this.video, 0, 0, this.canvas.width, this.canvas.height);
      }
    }, 1000 / FPS);
    this.recorder = new MediaRecorder(this.stream, {
      mimeType: mime,
      videoBitsPerSecond: VIDEO_BITS,
      audioBitsPerSecond: AUDIO_BITS,
    });
    this.recorder.addEventListener("dataavailable", (event) => {
      if (event.data.size > 0) this.chunks.push(event.data);
    });
    this.stopped = new Promise((resolve) => {
      this.recorder.addEventListener("stop", () => resolve(), { once: true });
      this.recorder.addEventListener("error", () => resolve(), { once: true });
    });
    this.startedAt = performance.now();
    // Chunks every 5 s, so a recorder that dies mid-game still leaves what it had.
    this.recorder.start(5000);
    this.limitTimer = window.setTimeout(() => this.halt(), MAX_CLIP_MS);
  }

  /** Starts recording, or returns null when the browser can't. Never throws: a clip is a
   *  bonus for the doctor, and the game must run without one. */
  static start(
    video: HTMLVideoElement,
    audio: MediaStreamTrack[],
    timelineStart: number,
  ): ClipRecorder | null {
    const mime = pickMime();
    if (!mime) return null;
    try {
      return new ClipRecorder(video, audio, mime, timelineStart);
    } catch (error) {
      console.warn("[clip] recording could not start", error);
      return null;
    }
  }

  /** Stops and returns the clip, or null if nothing usable was recorded. */
  async finish(): Promise<Clip | null> {
    const durationMs = Math.round(performance.now() - this.startedAt);
    this.halt();
    await this.stopped;
    if (this.chunks.length === 0) return null;
    const contentType: ClipType = this.mime.startsWith("video/mp4") ? "video/mp4" : "video/webm";
    return {
      blob: new Blob(this.chunks, { type: contentType }),
      contentType,
      durationMs: Math.min(durationMs, MAX_CLIP_MS),
      offsetMs: Math.max(0, Math.round(this.startedAt - this.timelineStart)),
    };
  }

  /** Stops and throws the recording away (the game was stopped or abandoned). */
  discard() {
    this.halt();
    this.chunks.length = 0;
  }

  private halt() {
    window.clearInterval(this.drawTimer);
    window.clearTimeout(this.limitTimer);
    if (this.recorder.state !== "inactive") this.recorder.stop();
    // Only the canvas track is ours to stop: the audio track belongs to the camera session.
    this.stream.getVideoTracks().forEach((track) => track.stop());
  }

  private sizeCanvas() {
    const { videoWidth: width, videoHeight: height } = this.video;
    if (!width || !height) return;
    const scale = LONG_EDGE / Math.max(width, height);
    // Even sizes: some encoders refuse odd ones.
    const w = Math.round((width * scale) / 2) * 2;
    const h = Math.round((height * scale) / 2) * 2;
    if (this.canvas.width !== w || this.canvas.height !== h) {
      this.canvas.width = w;
      this.canvas.height = h;
    }
  }
}
