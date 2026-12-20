// The Catalogue (Spec 4.2): the English source of every fixed Guest-facing string. One file, read by
// both the API (api/src/wedding_api/catalogue/en.json) and this build, which bundles the English so
// Guest pages render before (or without) a translation bundle. Add Guest-facing text there, never here.
import source from "../../../api/src/wedding_api/catalogue/en.json";

export type CatalogueKey = keyof typeof source;

export const ENGLISH = Object.fromEntries(Object.entries(source).map(([key, entry]) => [key, entry.en])) as Record<
  CatalogueKey,
  string
>;

export function isCatalogueKey(key: string): key is CatalogueKey {
  return Object.prototype.hasOwnProperty.call(ENGLISH, key);
}
