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

registerSetupSection({
  key: "places",
  title: "Places",
  description: "Stations, airports, hotels and venues: search for them, add them, pin them and merge duplicates.",
  permission: "manage_setup",
  path: "/places",
});

registerSetupSection({
  key: "unpinned-queue",
  title: "Unpinned queue",
  description: "Places still waiting for a pin, so Cab Pooling can use them.",
  permission: "manage_bookings",
  path: "/places/unpinned",
});

registerSetupSection({
  key: "hotels",
  title: "Hotels",
  description: "Hotels from a Place, their Room Types and the Room Blocks held for the wedding nights.",
  permission: "manage_setup",
  path: "/hotels",
});

registerSetupSection({
  key: "vendors",
  title: "Vendors",
  description: "Caterers, cab agencies, decorators and other businesses the families hire, by city.",
  permission: "manage_setup",
  path: "/vendors",
});

registerSetupSection({
  key: "vehicle-types",
  title: "Vehicle Types",
  description: "Sedan, SUV, Tempo Traveller: seats, step-free and wheelchair-ready, and the usual price per trip.",
  permission: "manage_setup",
  path: "/vehicle-types",
});
