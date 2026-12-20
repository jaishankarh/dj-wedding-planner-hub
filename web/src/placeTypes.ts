// Shared by the place picker and the Places screens (Spec 6.1, #303).

export type PlaceRow = {
  id: string;
  name: string;
  address: string | null;
  city: string;
  kind: string;
  lat: number | null;
  lng: number | null;
  pin_source: "google" | "hand" | null;
  unpinned: boolean;
  unpinned_reason: string | null;
  google_place_id: string | null;
  scope: string;
  merged_into: string | null;
};
/** What "choose" mode hands back: the suggestion to send to a Place's pin route. */
export type Chosen = { place_ref: string; session: string };

export const KINDS: [string, string][] = [
  ["station", "Station"],
  ["airport", "Airport"],
  ["hotel", "Hotel"],
  ["venue", "Venue"],
  ["home", "Home"],
  ["other", "Other"],
];

export const PROBLEMS: Record<string, string> = {
  pin_unreadable: "We couldn't read that pin. Paste a Google Maps link, or type latitude and longitude like 12.97, 77.59.",
  google_place_taken: "Another Place already uses that map place. Merge the two instead.",
  place_search_unavailable: "Place search isn't available right now. You can still type the place.",
  hotel_on_both_places: "Both Places have a Hotel. Only one Hotel can stay; change the Hotels first.",
  place_merged: "That Place was merged into another one.",
  not_found: "That Place isn't there any more.",
  invalid_request: "Check the name and city, then try again.",
};
export const problem = (code: string | undefined) => PROBLEMS[code ?? ""] ?? "That didn't work. Try again.";

