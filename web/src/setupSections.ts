/**
 * The Setup Panel's section registry (Spec 3.1). A later spec adds its section by calling
 * `registerSetupSection` once (in `setupSectionList.ts`); the Setup home lists every registered
 * section the person holds the Permission for, in registration order, and never needs editing.
 */
export type SetupSection = {
  key: string;
  title: string;
  description: string;
  /** The Permission a person needs to see the section (the API still checks every call). */
  permission: string;
  path: string;
};

const sections: SetupSection[] = [];

export function registerSetupSection(section: SetupSection) {
  const at = sections.findIndex((s) => s.key === section.key);
  if (at >= 0) sections[at] = section;
  else sections.push(section);
}

/** The sections this person may use. */
export function sectionsFor(permissions: string[]): SetupSection[] {
  return sections.filter((s) => permissions.includes(s.permission));
}
