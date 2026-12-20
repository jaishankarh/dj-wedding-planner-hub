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
