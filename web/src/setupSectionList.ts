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

registerSetupSection({
  key: "help-number",
  title: "Help Number",
  description: "Who Guests call when they can't get in, shown wherever they get stuck.",
  permission: "manage_setup",
  path: "/help-number",
});

registerSetupSection({
  key: "card-qr",
  title: "Card QR",
  description: "The QR code and address printed on every wedding card, for the card designer.",
  permission: "manage_setup",
  path: "/card-qr",
});
