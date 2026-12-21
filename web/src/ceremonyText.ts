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
  /** The venue as a Place, for staff only (Spec 6.1, #308). */
  venue_place?: VenuePlace | null;
  dated: boolean;
  has_proposed_change?: boolean;
};

export type VenuePlace = { id: string; name: string; lat: number | null; lng: number | null; pin_source: "google" | "hand" | null };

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

/** C, the first Ceremony, as staff screens show it: its day, or Date to be announced while no Ceremony has a date. */
export function firstCeremonyText(p: Pick<Programme, "first_ceremony_date">): string {
  return p.first_ceremony_date ? dayText(p.first_ceremony_date) : TBA_DATE;
}

/** How many Ceremonies are still Date to be announced. */
export function undatedText(count: number): string {
  return count === 0 ? "Every Ceremony has a date." : count === 1 ? "1 Ceremony still has no date." : `${count} Ceremonies still have no date.`;
}

export function whenText(c: { date: string | null; start_time: string | null }): string {
  if (!c.date) return TBA_DATE;
  return c.start_time ? `${dayText(c.date)} · ${timeText(c.start_time)}` : dayText(c.date);
}

export function whereText(c: { venue: string | null; city: string }): string {
  return `${c.venue ?? TBA_VENUE}, ${c.city}`;
}

export type Schedule = { date: string | null; start_time: string | null; venue: string | null; venue_place_id?: string | null; city: string };
export const SCHEDULE_FIELDS = ["date", "start_time", "venue", "city"] as const;
export type ScheduleField = (typeof SCHEDULE_FIELDS)[number];
export const FIELD_LABELS: Record<ScheduleField | "venue_place_id", string> = { date: "Date", start_time: "Start time", venue: "Venue", venue_place_id: "Venue place", city: "City" };

/** A venue Place a change shows to the Super Admin (name, city, where its pin came from). */
export type PlaceView = { id: string; name: string; city: string; lat: number | null; lng: number | null; pin_source: "google" | "hand" | null };
export function placeText(p: PlaceView | null | undefined): string {
  if (!p) return "None";
  return `${p.name}, ${p.city} · ${p.pin_source === "google" ? "Google pin" : p.pin_source === "hand" ? "Hand pin" : "Unpinned"}`;
}

/** One schedule field as staff read it. */
export function fieldText(field: ScheduleField, s: Schedule): string {
  if (field === "date") return s.date ? dayText(s.date) : TBA_DATE;
  if (field === "start_time") return s.start_time ? timeText(s.start_time) : "Not set";
  if (field === "venue") return s.venue ?? TBA_VENUE;
  return s.city;
}

export const STATUS_LABELS: Record<string, string> = {
  proposed: "Proposed",
  confirmed: "Confirmed",
  declined: "Declined",
  withdrawn: "Withdrawn",
  superseded: "Superseded",
};

export function whenDone(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
}

/** Who may propose a Schedule Change: any Admin (by Role) or anyone holding Manage Setup. */
export const mayPropose = (permissions: string[] | undefined) =>
  !!permissions && (permissions.includes("propose_schedule_change") || permissions.includes("manage_setup"));
