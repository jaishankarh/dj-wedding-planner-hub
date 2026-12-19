/** Display names for the staff Roles, the one list every screen uses. */
export const ROLE_LABELS: Record<string, string> = {
  super_admin: "Super Admin",
  admin: "Admin",
  inviter: "Inviter",
  coordinator: "Coordinator",
};

/** The Roles the app may give (never the Super Admin). */
export const ASSIGNABLE_ROLES = ["admin", "inviter", "coordinator"] as const;
