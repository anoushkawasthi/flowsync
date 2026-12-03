// Dates, times and counts, as people read them.

import type { Meeting, Ms } from "@buildberry/contracts";

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** A moment as the clock showed it where it was written down, held in a date's UTC fields. */
function there(when: string, plus: Ms = 0): Date {
  const [, sign, hours, minutes] = /([+-])(\d\d):(\d\d)$/.exec(when) ?? [null, "+", "0", "0"];
  const offset = (Number(hours) * 60 + Number(minutes)) * (sign === "-" ? -1 : 1);
  return new Date(Date.parse(when) + offset * 60_000 + plus);
}

const two = (number: number) => String(number).padStart(2, "0");

/** "14:12" */
export function clock(when: string, plus: Ms = 0): string {
  const date = there(when, plus);
  return `${two(date.getUTCHours())}:${two(date.getUTCMinutes())}`;
}

/** "2 Dec" */
export function day(when: string): string {
  const date = there(when);
  return `${date.getUTCDate()} ${MONTHS[date.getUTCMonth()]}`;
}

/** "Wed 2 Dec" */
export const weekday = (when: string) => `${DAYS[there(when).getUTCDay()]} ${day(when)}`;

export const minutes = (ms: Ms) => Math.floor(ms / 60_000);

export const count = (number: number, one: string, more = `${one}s`) => `${number} ${number === 1 ? one : more}`;

/** "38 min", and "under a minute" for a very short one. */
export const long = (ms: Ms) => (ms < 60_000 ? "under a minute" : `${minutes(ms)} min`);

/** "2 minutes" or "40 seconds" */
export const spell = (ms: Ms) =>
  ms < 90_000 ? count(Math.max(1, Math.round(ms / 1000)), "second") : count(Math.round(ms / 60_000), "minute");

/** "Thu 26 Nov, 38 min" */
export const when = (meeting: Meeting) =>
  `${weekday(meeting.began_at)}, ${meeting.length === null ? "on now" : long(meeting.length)}`;
