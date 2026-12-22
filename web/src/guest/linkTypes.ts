// What `GET /api/link/home` answers (api/src/wedding_api/link_home.py). Ceremony text is already in the page's language.

import type { CatalogueKey } from "./catalogue";

export type AgeGroup = "adult" | "teen" | "child" | "infant";
export type LinkGuest = { id: string; name: string; age_group: AgeGroup; ceremonies: string[] };
export type LinkAsset = { id: string; kind: "card" | "image" | "video"; label: string; url: string; content_type: string };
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
