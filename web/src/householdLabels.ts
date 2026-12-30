// Display names for the Households screens (staff, English only). The API stores the codes.

export const SIDE_LABELS: Record<string, string> = { bride: "Bride's Side", groom: "Groom's Side" };
export const LANGUAGE_LABELS: Record<string, string> = { en: "English", kn: "Kannada", ta: "Tamil", hi: "Hindi" };
/** The Channels a person can send by from their own apps. */
export const PERSONAL_CHANNELS = ["email", "whatsapp", "signal", "telegram"];

export const CHANNEL_LABELS: Record<string, string> = {
  email: "Email",
  whatsapp: "WhatsApp",
  signal: "Signal",
  telegram: "Telegram",
  hand_delivery: "Hand Delivery",
  post: "Post/Courier",
};
export const HOW_LABELS: Record<string, string> = {
  app: "Typed in by me",
  phone: "By phone",
  in_person: "In person",
  family_list: "From the family's list",
};
/** How a family told a member of staff who is coming (attendance recorded on behalf, Spec 4.3). */
export const HEARD_LABELS: Record<string, string> = { phone: HOW_LABELS.phone, in_person: HOW_LABELS.in_person, message: "By message" };
export const STAY_NEED_LABELS: Record<string, string> = { host_arranged: "Host-arranged", self_arranged: "Self-arranged", not_needed: "Not needed" };
export const DIET_LABELS: Record<string, string> = { veg: "Veg", non_veg: "Non-veg", jain: "Jain" };
export const FOOD_NEED_LABELS: Record<string, string> = { no_sugar: "No sugar", low_salt: "Low salt", satvik: "Satvik", vegan: "Vegan" };
export const ACCESS_NEED_LABELS: Record<string, string> = {
  wheelchair: "Wheelchair",
  no_stairs: "Can't manage stairs",
  walking_help: "Needs help walking",
};
export const APP_LABELS: Record<string, string> = { whatsapp: "WhatsApp", signal: "Signal", telegram: "Telegram" };
export const CONTACT_KIND_LABELS: Record<string, string> = { phone: "Phone", email: "Email", postal: "Postal address" };

/** What each Preferred Channel needs, for the "can't be reached" warning. */
export const CHANNEL_NEEDS: Record<string, string> = {
  email: "add an email address",
  whatsapp: "add a phone with WhatsApp ticked",
  signal: "add a phone with Signal ticked",
  telegram: "add a phone with Telegram ticked",
  post: "add a postal address",
};

/** The Household history's actions in plain words. */
export const ACTION_LABELS: Record<string, string> = {
  household_created: "Household added",
  household_changed: "Household changed",
  household_removed: "Household removed",
  guest_added: "Guest added",
  guest_changed: "Guest changed",
  minor_details_erased: "Child's age, food and access needs deleted (guardian consent withdrawn)",
  attendance_answered: "Attendance answered",
  stay_answered: "Travel and stay answered",
  travel_answered: "Travel answered",
  transfer_answered: "Local rides answered",
  guest_removed: "Guest removed",
  contact_added: "Contact added",
  contact_corrected: "Contact corrected",
  contact_changed: "Contact changed",
  contact_removed: "Contact removed",
  invitation_added: "Invited to a Ceremony",
  invitation_ended: "Invitation ended",
  exclusion_added: "Left out of a Ceremony",
  exclusion_ended: "Exclusion ended",
  invitation_reviewed: "Added after the Invitation: looked at",
  individual_invitation_added: "Invited alone to a Ceremony",
  individual_invitation_ended: "Own Invitation ended",
  link_issued: "Link issued",
  link_reissued: "Link replaced",
  link_revoked: "Link stopped",
};

/** Google Maps at a pin, opened from a Household's Home location. No Google call is made by the app. */
export function mapsUrl(location: { lat: number; lng: number }): string {
  return `https://www.google.com/maps/search/?api=1&query=${location.lat},${location.lng}`;
}

/** A pin as typed: "12.3051, 76.6551". */
export function formatLocation(location: { lat: number; lng: number }): string {
  return `${location.lat}, ${location.lng}`;
}

/** A phone as people read it: "+91 98450 12345" for India, the E.164 value otherwise. */
export function formatPhone(value: string): string {
  const india = value.match(/^\+91(\d{5})(\d{5})$/);
  return india ? `+91 ${india[1]} ${india[2]}` : value;
}

const FIELD_MESSAGES: Record<string, string> = {
  required: "is needed",
  too_long: "is too long",
  invalid_side: "must be the Bride's or the Groom's Side",
  invalid_language: "must be one of the four languages",
  invalid_channel: "must be one of the Channels",
  invalid_how: "must say how the details were given",
  nothing_to_change: "has nothing to change",
  invalid_phone: "isn't a phone number we can use. A number outside India needs its + country code",
  invalid_email: "isn't an email address we can use",
  invalid_pin: "must be a 6-digit PIN code",
  invalid_postal_code: "must be up to 12 letters, digits, spaces or dashes",
  invalid_country: "must be one of the listed countries",
  maps_short_link: "is a short link we can't read. Open it, then paste the long link from the address bar, or the coordinates (e.g. 12.9716, 77.5946)",
  invalid_location: "needs a Google Maps link with the pin in it, or the coordinates (e.g. 12.9716, 77.5946)",
  location_out_of_range: "is off the map: latitude goes from -90 to 90 and longitude from -180 to 180",
  invalid_kind: "must be a phone, an email or a postal address",
  invalid_apps: "can only be WhatsApp, Signal or Telegram",
  invalid_owner: "must be one of this Household's Guests",
  invalid_diet: "must be Veg, Non-veg, Jain or not answered",
  invalid_food_needs: "can only be No sugar, Low salt, Satvik or Vegan",
  invalid_access_needs: "can only be Wheelchair, Can't manage stairs or Needs help walking",
  invalid_staff_note: "isn't right",
  invalid_birth_date: "must be a date",
  birth_date_in_future: "can't be in the future",
  birth_date_too_old: "can't be more than 120 years ago",
  invalid_age: "must be a whole number of years from 0 to 120",
  age_and_birth_date: "can't be given with a birth date: give one or the other",
  minor_cannot_own_contact: "would make a Guest with their own phone number or email a minor. Move that Contact to the Household first",
};

export const AGE_GROUP_LABELS: Record<string, string> = { infant: "Infant", child: "Child", teen: "Teen", adult: "Adult" };

const CONFLICTS: Record<string, string> = {
  already_linked: "This Household already has that Contact.",
  already_removed: "This Household was already removed.",
  not_proposed: "This proposal has already been decided or withdrawn.",
  not_invited: "This Household isn't invited to that Ceremony any more.",
  all_excluded: "That would leave everyone in the Household out. End the Household's Invitation instead.",
  not_excluded: "That Guest isn't left out any more.",
  not_flagged: "Someone has already looked at that.",
  already_invited: "That Guest is already invited through the Household's Invitation.",
  excluded: "That Guest is left out of this Ceremony. Untick the Exclusion instead.",
  individually_invited: "That Guest is invited alone to this Ceremony. End their own Invitation first.",
};

/** The Size Cap refusal (409 household_full) with the real numbers: at the cap, over it after the cap was lowered, or a new Household with too many. */
export function householdFull(size_cap: number, guest_count: number): string {
  const guests = (n: number) => (n === 1 ? "1 Guest" : `${n} Guests`);
  if (guest_count === size_cap) return `This Household already has ${guests(guest_count)}, the most allowed.`;
  if (guest_count > size_cap) return `This Household already has ${guests(guest_count)}, more than the ${size_cap} now allowed.`;
  return `A Household can have at most ${guests(size_cap)}.`;
}

/** A refusal in plain words: a 422's field codes ("Household name is needed."), a 409, a 404. Never repeats the value. */
export async function problemOf(response: Response, labels: Record<string, string> = {}): Promise<string> {
  const body = await response.json().catch(() => ({}));
  if (response.status === 404) return "That Household isn't there any more.";
  if (response.status === 403) return "You need Enter RSVPs to enter ages or change a minor's details.";
  if (response.status === 409 && body.error === "household_full") return householdFull(body.size_cap, body.guest_count);
  if (response.status === 409 && body.error === "over_quota" && typeof body.message === "string") return body.message;
  if (response.status === 409) return CONFLICTS[body.error] ?? "That can't be done now.";
  const fields = (body.fields ?? {}) as Record<string, string>;
  const lines = Object.entries(fields).map(([field, code]) => {
    const guest = field.match(/^guests\.(\d+)\.(.+)$/);
    const name = guest ? `Guest ${Number(guest[1]) + 1}'s ${guest[2]}` : (labels[field] ?? field.replace(/_/g, " "));
    return `${name} ${FIELD_MESSAGES[code] ?? "isn't right"}.`;
  });
  return lines.length ? lines.join(" ") : "That didn't work. Try again.";
}
