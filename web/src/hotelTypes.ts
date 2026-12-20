// Shared by the Hotels screen and its tests (Spec 6.1, #305).

export type HotelRow = {
  id: string;
  place_id: string;
  name: string;
  city: string;
  address: string | null;
  unpinned: boolean;
  vendor_id: string | null;
  vendor_name: string | null;
  id_required_at_check_in: boolean;
  check_in_time: string | null;
  check_out_time: string | null;
  note: string | null;
  active_room_types: number;
  room_types?: RoomTypeRow[];
};

export type RoomTypeRow = {
  id: string;
  hotel_id: string;
  name: string;
  sleeps: number;
  max_occupancy: number;
  features: string[];
  active: boolean;
  /** Present only for a View Costs holder. */
  usual_price_per_night?: number | null;
  extra_bed_price?: number | null;
};

export type BlockRow = { night: string; rooms_held: number; release_date: string };

/** The feature codes (Spec 6a.2 maps Access Needs onto them) and how staff read them. */
export const FEATURES: [string, string][] = [
  ["ground_floor_or_lift", "Ground floor or lift access"],
  ["accessible_bathroom", "Accessible bathroom"],
  ["western_toilet", "Western toilet"],
  ["ac", "AC"],
  ["extra_bed_allowed", "Extra bed allowed"],
];

export const PROBLEMS: Record<string, string> = {
  max_below_sleeps: "Max occupancy can't be lower than how many it sleeps.",
  block_release_after_night: "The release date can't be after the night.",
  price_needs_view_costs: "You need the View Costs permission to set prices.",
  hotel_exists: "That Place already has a Hotel.",
  room_type_name_taken: "This Hotel already has a Room Type with that name.",
  invalid_request: "Check the values, then try again.",
  not_found: "That isn't there any more.",
};
export const problem = (code: string | undefined) => PROBLEMS[code ?? ""] ?? "That didn't work. Try again.";

export function nightText(iso: string): string {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

export const rupees = (n: number) => `₹${n.toLocaleString("en-IN")}`;
