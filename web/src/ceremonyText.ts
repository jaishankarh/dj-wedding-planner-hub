// How staff screens show a Ceremony's schedule (English; Guest-facing text is Spec 4.2's).

export type Ceremony = {
  id: string;
  name: string;
  kind: string;
  kind_label: string;
  city: string;
  date: string | null;
  start_time: string | null;
  venue: string | null;
  dated: boolean;
  has_proposed_change?: boolean;
};

export type Programme = { ceremonies: Ceremony[]; first_ceremony_date: string | null; undated_count: number };

export const TBA_DATE = "Date to be announced";
export const TBA_VENUE = "Venue to be announced";

/** "Sun, 14 Feb 2027" for a calendar date in India ("2027-02-14"). */
export function dayText(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

/** "9:30 am" for "09:30". */
export function timeText(hhmm: string): string {
  const [h, m] = hhmm.split(":").map(Number);
  return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "am" : "pm"}`;
}

export function whenText(c: { date: string | null; start_time: string | null }): string {
  if (!c.date) return TBA_DATE;
  return c.start_time ? `${dayText(c.date)} · ${timeText(c.start_time)}` : dayText(c.date);
}

export function whereText(c: { venue: string | null; city: string }): string {
  return `${c.venue ?? TBA_VENUE}, ${c.city}`;
}
