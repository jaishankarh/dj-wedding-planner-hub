import { DIET_LABELS, FOOD_NEED_LABELS } from "./householdLabels";

// A saved Headcount's split (Spec 6c.1) and the words for its parts, shared by the screens that show it.

export type Split = { by_diet: Record<string, number>; by_food_need: Record<string, number>; plates: Record<string, number> | null };

export const PLATE_LABELS: Record<string, string> = { adult: "Adult plates", child: "Child plates", infant: "Infants (no plate)" };

export const PARTS = [
  { key: "by_diet", title: "Diet", labels: DIET_LABELS as Record<string, string> },
  { key: "by_food_need", title: "Food Need", labels: FOOD_NEED_LABELS as Record<string, string> },
  { key: "plates", title: "Plates", labels: PLATE_LABELS },
] as const;
