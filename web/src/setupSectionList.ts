import { registerSetupSection } from "./setupSections";

// Every Setup Panel section, one registration each. Add yours here (Places, Hotels, ...).

registerSetupSection({
  key: "ceremonies",
  title: "Ceremonies",
  description: "Add Ceremonies, rename them and set their Kind.",
  permission: "manage_setup",
  path: "/ceremonies",
});

registerSetupSection({
  key: "ceremony-kinds",
  title: "Ceremony Kinds",
  description: "Marriage and Reception & Party, and the city each new Ceremony starts in.",
  permission: "manage_setup",
  path: "/ceremony-kinds",
});
