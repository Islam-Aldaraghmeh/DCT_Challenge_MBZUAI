/** Date helpers: ISO strings in, readable text out. */
import type { Period, Point } from "../api/types";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export const shortDate = (iso: string) => {
  const [year, month, day] = iso.split("-").map(Number);
  return `${day} ${MONTHS[month - 1]} ${year}`;
};

export const monthName = (iso: string) => MONTHS[Number(iso.slice(5, 7)) - 1];

export const WEEKDAYS = ["M", "T", "W", "T", "F", "S", "S"];

const DAY_NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const LONG_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

export const dayName = (iso: string) => DAY_NAMES[new Date(`${iso}T00:00:00Z`).getUTCDay()];

export function addDays(iso: string, days: number) {
  const date = new Date(`${iso}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

/** Two dates as one span: "1–7 Sep 2025", "29 Sep – 5 Oct 2025", "29 Dec 2025 – 4 Jan 2026". */
export function spanText(first: string, last: string) {
  const [y1, m1, d1] = first.split("-").map(Number);
  const [y2, m2, d2] = last.split("-").map(Number);
  if (y1 !== y2) return `${shortDate(first)} – ${shortDate(last)}`;
  if (m1 !== m2) return `${d1} ${MONTHS[m1 - 1]} – ${d2} ${MONTHS[m2 - 1]} ${y2}`;
  return `${d1}–${d2} ${MONTHS[m2 - 1]} ${y2}`;
}

/** What one chart point covers, in words: "Mon 1 Sep 2025" / "Week 37: 8–14 Sep 2025" / "September 2025". */
export function periodText(start: string, period: Period) {
  if (period === "day") return `${dayName(start)} ${shortDate(start)}`;
  if (period === "week") return `Week ${isoWeek(start)}: ${spanText(start, addDays(start, 6))}`;
  return `${LONG_MONTHS[Number(start.slice(5, 7)) - 1]} ${start.slice(0, 4)}`;
}

/** ISO week number of a YYYY-MM-DD date (the backend labels weeks the same way). */
export function isoWeek(iso: string) {
  const date = new Date(Date.UTC(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8, 10))));
  const day = date.getUTCDay() || 7;
  date.setUTCDate(date.getUTCDate() + 4 - day);
  const yearStart = Date.UTC(date.getUTCFullYear(), 0, 1);
  return Math.ceil(((date.getTime() - yearStart) / 86400000 + 1) / 7);
}

/** The Monday of a date's week / the first of its month / the day itself, as YYYY-MM-DD. */
export function periodStart(iso: string, period: Period) {
  if (period === "day") return iso;
  if (period === "month") return `${iso.slice(0, 7)}-01`;
  const date = new Date(`${iso}T00:00:00Z`);
  const day = date.getUTCDay() || 7;
  date.setUTCDate(date.getUTCDate() - (day - 1));
  return date.toISOString().slice(0, 10);
}

export function periodLabel(start: string, period: Period) {
  if (period === "day") return `${Number(start.slice(8, 10))} ${monthName(start)}`;
  if (period === "week") return `W${isoWeek(start)}`;
  return `${monthName(start)} ${start.slice(0, 4)}`;
}

/** All-zero points from the forecast date to the end of the window: the empty chart before any scenario runs. */
export function emptyPoints(forecastDate: string, windowEnd: string, period: Period): Point[] {
  const points: Point[] = [];
  const date = new Date(`${forecastDate}T00:00:00Z`);
  const end = new Date(`${windowEnd}T00:00:00Z`);
  let last = "";
  while (date <= end) {
    const start = periodStart(date.toISOString().slice(0, 10), period);
    if (start !== last) {
      points.push({ start, label: periodLabel(start, period), normal: 0, low: 0, high: 0, noise: 0 });
      last = start;
    }
    date.setUTCDate(date.getUTCDate() + 1);
  }
  return points;
}
