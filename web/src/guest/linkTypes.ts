// What `GET /api/link/home` answers (api/src/wedding_api/link_home.py). Ceremony text is already in the page's language.

import type { CatalogueKey } from "./catalogue";
import type { Language } from "./i18n";

export type AgeGroup = "adult" | "teen" | "child" | "infant";
export type LinkGuest = { id: string; name: string; age_group: AgeGroup; ceremonies: string[] };
export type LinkAsset = { id: string; kind: "card" | "image" | "video"; language: Language | null; url: string; content_type: string };
export type LinkExternalLinks = { photo_album?: string; live_stream?: string };
export type LinkCeremony = {
  id: string;
  name: string;
  kind: "marriage" | "reception_party";
  city: string;
  date: string;
  date_tba: boolean;
  start_time: string | null;
  venue: string;
  venue_tba: boolean;
  assets: LinkAsset[];
  external_links: LinkExternalLinks;
};
export type LinkHomeData = {
  kind: "household" | "guest";
  language: string;
  opens_on: string | null;
  household: { name: string };
  guests: LinkGuest[];
  ceremonies: LinkCeremony[];
};

// Catalogue keys for the API's fixed values.
export const AGE_GROUP_KEYS: Record<AgeGroup, CatalogueKey> = {
  adult: "age_group.adult", teen: "age_group.teen", child: "age_group.child", infant: "age_group.infant",
};
export const KIND_KEYS: Record<LinkCeremony["kind"], CatalogueKey> = {
  marriage: "ceremony.kind.marriage", reception_party: "ceremony.kind.reception_party",
};
export const ASSET_KEYS: Record<LinkAsset["kind"], CatalogueKey> = {
  card: "link.media.card", image: "link.media.image", video: "link.media.video",
};

// One entry of `GET /api/link/consents` (api/src/wedding_api/consents.py `listed`).
export type LinkConsent = {
  id: string;
  kind: "privacy_notice" | "health_note" | "guardian" | "id_proof";
  guest: { id: string; name: string } | null; // null: the Household's own
  given_by: { id: string; name: string } | null;
  given_as: "self" | "guardian" | null;
  via: "household_link" | "guest_link" | "staff_on_behalf" | "card_qr";
  version: number;
  current: boolean; // given on the current wording
  language: string | null;
  given_at: string;
  withdrawn_at: string | null;
  withdrawable: boolean;
};

// What `GET /api/link/privacy-notice` answers (api/src/wedding_api/privacy_notice.py): the wording already
// in `language`, its version, and whether this link has accepted it (`update`: an older one was).
export type PrivacyNoticeData = {
  version: number;
  language: string;
  accepted: boolean;
  update: boolean;
  change: string | null;
  summary: string[];
  more: { title: string; text: string[] }[];
  contact: string | null;
};
