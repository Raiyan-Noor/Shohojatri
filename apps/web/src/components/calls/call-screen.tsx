"use client";

import {
  Camera,
  CameraOff,
  Copy,
  ExternalLink,
  Mic,
  MicOff,
  PhoneOff,
  RefreshCw,
  SignalHigh,
  SignalLow,
  SignalMedium,
  SignalZero,
  SwitchCamera,
  UserRound,
  Volume2,
  WifiOff,
  type LucideIcon,
} from "lucide-react";
import { useNow, useTranslations } from "next-intl";
import { useEffect, useState, useSyncExternalStore } from "react";

import { QueryView } from "@/components/app/query-view";
import { CounsellorPanel } from "@/components/counselling/counsellor-panel";
import { EmergencyNote, useFormatWhen } from "@/components/counselling/parts";
import { Button, buttonClasses } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useErrorMessage } from "@/lib/api/error-message";
import { chromeIntentUrl, inAppBrowser, isAndroid } from "@/lib/calls/browser";
import { dataUse, playTestTone, useMicCheck } from "@/lib/calls/devices";
import { type Quality, useCall } from "@/lib/calls/use-call";
import { type Booking, useBooking, useJoinCall } from "@/lib/counselling/queries";
import { phaseOf } from "@/lib/counselling/rules";
import { cx } from "@/lib/cx";
import { Link } from "@/lib/i18n/navigation";

type Grant = { url: string; token: string };

/** `/counselling/bookings/[id]/call` (§7): pre-join → the call → after. */
export function CallScreen({ bookingId }: { bookingId: number }) {
  const booking = useBooking(bookingId);
  return <QueryView query={booking}>{(data) => <Call booking={data} />}</QueryView>;
}

function Call({ booking }: { booking: Booking }) {
  const t = useTranslations("calls");
  const now = useNow({ updateInterval: 15_000 });
  const [grant, setGrant] = useState<Grant | null>(null);
  const [ended, setEnded] = useState(false);

  const main = ended ? (
    <AfterCall booking={booking} />
  ) : grant ? (
    <InCall booking={booking} grant={grant} onEnd={() => setEnded(true)} />
  ) : phaseOf(booking, now) === "joinable" ? (
    <PreJoin booking={booking} onJoined={setGrant} />
  ) : (
    <NotOpen booking={booking} now={now} />
  );

  if (booking.viewer !== "counsellor") {
    return <div className="mx-auto flex w-full max-w-(--reading-max) flex-col gap-5">{main}</div>;
  }
  // The doctor gets the child's summary and Shohojatri AI beside the call (§6.1): a second
  // column on a laptop, under the controls on a phone. The panel stays mounted as the call
  // starts and ends, so a conversation with the AI carries on through it.
  return (
    <div className="mx-auto grid w-full max-w-(--reading-max) gap-5 lg:max-w-none lg:grid-cols-[minmax(0,1fr)_400px] lg:items-start">
      <div className="flex min-w-0 flex-col gap-5">{main}</div>
      <aside
        aria-label={t("sidePanel")}
        className="lg:sticky lg:top-4 lg:max-h-[calc(100dvh-2rem)] lg:overflow-y-auto lg:overscroll-contain"
      >
        <CounsellorPanel booking={booking} now={now} />
      </aside>
    </div>
  );
}

function NotOpen({ booking, now }: { booking: Booking; now: Date }) {
  const t = useTranslations("calls");
  // The page can be opened days early, so the day matters as much as the time.
  const formatWhen = useFormatWhen();
  const phase = phaseOf(booking, now);
  return (
    <Card className="flex flex-col gap-3">
      <p className="m-0">
        {phase === "upcoming"
          ? t("notYet", { when: formatWhen(booking.join_opens_at) })
          : t("closed")}
      </p>
      <Link
        href={`/counselling/bookings/${booking.id}`}
        className={buttonClasses({ variant: "secondary" })}
      >
        {t("backToSession")}
      </Link>
    </Card>
  );
}

/** Who is on the other end, as this viewer would name them. */
function useOtherName(booking: Booking): string {
  const t = useTranslations("calls");
  return booking.viewer === "parent"
    ? booking.counsellor.name
    : t("parentOf", { child: booking.child.name });
}

function PreJoin({ booking, onJoined }: { booking: Booking; onJoined: (grant: Grant) => void }) {
  const t = useTranslations("calls");
  const errorMessage = useErrorMessage();
  const join = useJoinCall(booking.id);
  const other = useOtherName(booking);
  const [checking, setChecking] = useState(false);
  const mic = useMicCheck(checking);
  const minutes = Math.round(
    (new Date(booking.ends_at).getTime() - new Date(booking.starts_at).getTime()) / 60_000,
  );
  const data = dataUse(minutes);

  return (
    <>
      <header className="flex flex-col gap-1">
        <h1 className="m-0 font-display text-h2 font-bold text-navy">{t("preJoinTitle")}</h1>
        <p className="m-0 text-text-2">{t("with", { name: other })}</p>
      </header>

      <InAppBrowserWarning />

      <Card className="flex flex-col gap-4">
        <div className="flex flex-col gap-2">
          <b>{t("micCheck")}</b>
          {!checking ? (
            <Button variant="secondary" icon={Mic} onClick={() => setChecking(true)}>
              {t("micTest")}
            </Button>
          ) : mic.status === "on" ? (
            <div className="flex flex-col gap-1">
              <div
                className="h-3 overflow-hidden rounded-pill bg-n-100"
                role="meter"
                aria-label={t("micLevel")}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(mic.level * 100)}
              >
                <div
                  className="h-full rounded-pill bg-leaf transition-[width] duration-75"
                  style={{ width: `${Math.round(mic.level * 100)}%` }}
                />
              </div>
              <span className="text-small text-text-2">{t("micSpeak")}</span>
            </div>
          ) : mic.status === "denied" || mic.status === "unavailable" ? (
            <p className="m-0 text-small text-danger">{t(`mic.${mic.status}`)}</p>
          ) : (
            <span className="text-small text-text-2">{t("micAsking")}</span>
          )}
        </div>
        <div className="flex flex-col gap-2">
          <b>{t("speakerCheck")}</b>
          <Button variant="secondary" icon={Volume2} onClick={playTestTone}>
            {t("speakerTest")}
          </Button>
        </div>
        <p className="m-0 flex items-start gap-2 text-[15px]">
          <CameraOff aria-hidden className="mt-0.5 size-5 shrink-0 text-navy" />
          {t("cameraOff")}
        </p>
        <p className="m-0 text-small text-text-2">
          {t("dataUse", {
            minutes,
            audio: data.audioMb,
            videoMin: data.videoMinMb,
            videoMax: data.videoMaxMb,
          })}
        </p>
        <p className="m-0 text-small text-text-2">{t("notRecorded")}</p>
        <Button
          size="lg"
          block
          loading={join.isPending}
          onClick={() => join.mutate(undefined, { onSuccess: onJoined })}
        >
          {t("join")}
        </Button>
        {join.isError && <p className="m-0 text-small text-danger">{errorMessage(join.error)}</p>}
      </Card>
      <EmergencyNote />
    </>
  );
}

/** Facebook's and Messenger's built-in browsers often block the camera and microphone. */
function InAppBrowserWarning() {
  const t = useTranslations("calls");
  const [copied, setCopied] = useState(false);
  // The server has no user agent: render nothing there, then the real answer in the browser.
  const env = useSyncExternalStore(
    noSubscription,
    () => browserEnv,
    () => null,
  );
  if (!env?.inApp) return null;
  return (
    <Card tone="warm" className="flex flex-col gap-3">
      <b>{t("inAppTitle")}</b>
      <p className="m-0 text-[15px]">{t("inAppBody")}</p>
      {env.android && (
        <a href={chromeIntentUrl(window.location.href)} className={buttonClasses()}>
          <ExternalLink aria-hidden className="size-5" />
          {t("openChrome")}
        </a>
      )}
      <Button
        variant="secondary"
        icon={Copy}
        onClick={() =>
          void navigator.clipboard?.writeText(window.location.href).then(
            () => setCopied(true),
            () => undefined,
          )
        }
      >
        {copied ? t("copied") : t("copyLink")}
      </Button>
    </Card>
  );
}

const noSubscription = () => () => undefined;
// Read once: the user agent doesn't change while the page is open.
const browserEnv =
  typeof window === "undefined"
    ? null
    : {
        inApp: inAppBrowser(navigator.userAgent) !== null,
        android: isAndroid(navigator.userAgent),
      };

const QUALITY: Record<Quality, LucideIcon> = {
  excellent: SignalHigh,
  good: SignalMedium,
  poor: SignalLow,
  lost: SignalZero,
  unknown: SignalMedium,
};

function InCall({ booking, grant, onEnd }: { booking: Booking; grant: Grant; onEnd: () => void }) {
  const t = useTranslations("calls");
  const {
    state,
    remoteVideo,
    localVideo,
    audioSink,
    toggleMic,
    toggleCamera,
    switchCamera,
    startAudio,
    leave,
  } = useCall(grant);
  const other = useOtherName(booking);
  const QualityIcon = QUALITY[state.quality];

  useEffect(() => {
    if (state.status === "ended") onEnd();
  }, [state.status, onEnd]);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between gap-3">
        <b className="text-text-1">{other}</b>
        <span className="inline-flex items-center gap-1.5 text-small text-text-2">
          <QualityIcon aria-hidden className="size-4" />
          {t(`quality.${state.quality}`)}
        </span>
      </div>

      {state.status === "reconnecting" && (
        <p
          role="status"
          className="m-0 flex items-center gap-2 rounded-md bg-amber-50 px-4 py-3 font-semibold text-amber-ink"
        >
          <RefreshCw aria-hidden className="size-5 animate-spin motion-reduce:animate-none" />
          {t("reconnecting")}
        </p>
      )}
      {state.status === "failed" && (
        <p
          role="alert"
          className="m-0 flex items-center gap-2 rounded-md bg-risk-high-bg px-4 py-3 font-semibold text-risk-high-ink"
        >
          <WifiOff aria-hidden className="size-5" />
          {t("failed")}
        </p>
      )}
      {state.deviceError && (
        <p className="m-0 rounded-md bg-amber-50 px-4 py-3 text-small text-amber-ink">
          {t("deviceError")}
        </p>
      )}

      <div className="relative aspect-[3/4] w-full overflow-hidden rounded-lg bg-navy-deep sm:aspect-video">
        <video
          ref={remoteVideo}
          autoPlay
          playsInline
          className={cx("size-full object-cover", !state.otherCameraOn && "hidden")}
        />
        {!state.otherCameraOn && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 text-white">
            <span className="flex size-20 items-center justify-center rounded-full bg-white/10">
              <UserRound aria-hidden className="size-10" />
            </span>
            <span className="px-6 text-center">
              {state.status === "connecting"
                ? t("connecting")
                : state.otherHere
                  ? t("audioOnly", { name: other })
                  : t("waiting", { name: other })}
            </span>
          </div>
        )}
        <video
          ref={localVideo}
          autoPlay
          playsInline
          muted
          className={cx(
            "absolute right-3 bottom-3 w-24 rounded-md border-2 border-white object-cover shadow-md sm:w-36",
            !state.cameraOn && "hidden",
            state.facing === "user" && "-scale-x-100",
          )}
        />
      </div>
      <div ref={audioSink} className="hidden" />

      {state.needsAudioTap && (
        <Button icon={Volume2} onClick={() => void startAudio()}>
          {t("tapForSound")}
        </Button>
      )}

      <div className="flex flex-wrap items-center justify-center gap-3">
        <Control
          icon={state.micOn ? Mic : MicOff}
          label={state.micOn ? t("mute") : t("unmute")}
          active={!state.micOn}
          onClick={() => void toggleMic()}
        />
        <Control
          icon={state.cameraOn ? Camera : CameraOff}
          label={state.cameraOn ? t("cameraOffAction") : t("cameraOnAction")}
          active={state.cameraOn}
          onClick={() => void toggleCamera()}
        />
        {state.cameraOn && (
          <Control
            icon={SwitchCamera}
            label={t("switchCamera")}
            onClick={() => void switchCamera()}
          />
        )}
        <button
          type="button"
          onClick={() => void leave()}
          className="inline-flex min-h-14 cursor-pointer items-center gap-2 rounded-pill bg-danger px-6 font-semibold text-white hover:bg-danger-hover"
        >
          <PhoneOff aria-hidden className="size-5" />
          {t("end")}
        </button>
      </div>
      {state.cameraOn && <p className="m-0 text-center text-small text-text-3">{t("videoData")}</p>}
    </div>
  );
}

function Control({
  icon: Icon,
  label,
  active = false,
  onClick,
}: {
  icon: LucideIcon;
  label: string;
  active?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      aria-pressed={active}
      title={label}
      className={cx(
        "inline-flex size-14 cursor-pointer items-center justify-center rounded-full border-[1.5px]",
        active ? "border-navy bg-navy text-white" : "border-border-2 bg-white text-navy",
      )}
    >
      <Icon aria-hidden className="size-6" />
    </button>
  );
}

function AfterCall({ booking }: { booking: Booking }) {
  const t = useTranslations("calls");
  return (
    <Card className="flex flex-col gap-3">
      <h1 className="m-0 font-display text-h2 font-bold text-navy">{t("endedTitle")}</h1>
      <p className="m-0">
        {booking.viewer === "counsellor" ? t("endedCounsellor") : t("endedParent")}
      </p>
      <p className="m-0 text-small text-text-2">{t("rejoin")}</p>
      <Link href={`/counselling/bookings/${booking.id}`} className={buttonClasses()}>
        {t("backToSession")}
      </Link>
    </Card>
  );
}
