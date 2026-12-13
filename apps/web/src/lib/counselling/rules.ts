/** Pure helpers for counselling sessions (COUNSELLING_SPEC §3, §7). No React, so Node's test
 *  runner can check them (`pnpm test:cv`). */

/** The parts of a booking these rules read. */
export type BookingTimes = {
  state: string;
  join_opens_at: string;
  join_closes_at: string;
  starts_at: string;
};

export type Phase =
  /** Held while the ৳10 payment completes. */
  | "paying"
  /** Confirmed, and the call isn't open yet. */
  | "upcoming"
  /** Confirmed, inside the join window. */
  | "joinable"
  /** Confirmed, the window has closed and the outcome is being decided. */
  | "settling"
  /** Any final state: completed, cancelled, no-show, interrupted, expired. */
  | "ended";

export function phaseOf(booking: BookingTimes, now: Date): Phase {
  if (booking.state === "held") return "paying";
  if (booking.state !== "confirmed") return "ended";
  const t = now.getTime();
  if (t < new Date(booking.join_opens_at).getTime()) return "upcoming";
  if (t < new Date(booking.join_closes_at).getTime()) return "joinable";
  return "settling";
}

// A brief is readable for a session that is going ahead or has happened (COUNSELLING_SPEC §6).
const BRIEF_STATES = [
  "confirmed",
  "completed",
  "interrupted",
  "no_show_parent",
  "no_show_counsellor",
];
const BRIEF_AFTER_END_MS = 24 * 3_600_000;

/** Whether the counsellor can read the shared brief, and ask Shohojatri AI about it, now. The
 *  API decides; this only keeps the screen from offering what it would refuse. */
export function briefReadable(
  booking: { state: string; ends_at: string; share_brief: boolean },
  now: Date,
): boolean {
  return (
    booking.share_brief &&
    BRIEF_STATES.includes(booking.state) &&
    now.getTime() <= new Date(booking.ends_at).getTime() + BRIEF_AFTER_END_MS
  );
}

/** Upcoming and joinable first (soonest first), then everything else (newest first). */
export function sortBookings<T extends BookingTimes>(bookings: T[], now: Date): T[] {
  const live = (b: T) => ["paying", "upcoming", "joinable"].includes(phaseOf(b, now));
  const at = (b: T) => new Date(b.starts_at).getTime();
  return [
    ...bookings.filter(live).sort((a, b) => at(a) - at(b)),
    ...bookings.filter((b) => !live(b)).sort((a, b) => at(b) - at(a)),
  ];
}

/** YYYY-MM-DD of an instant in Bangladesh, whatever the device's timezone. */
export function bdDay(iso: string): string {
  return new Date(iso).toLocaleDateString("en-CA", { timeZone: "Asia/Dhaka" });
}

/** Free slots grouped by Bangladesh day, in order, for the day-then-time picker. */
export function slotsByDay(slots: string[]): { day: string; slots: string[] }[] {
  const days = new Map<string, string[]>();
  for (const slot of [...slots].sort()) {
    const day = bdDay(slot);
    days.set(day, [...(days.get(day) ?? []), slot]);
  }
  return [...days].map(([day, list]) => ({ day, slots: list }));
}
