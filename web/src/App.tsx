import type { ReactNode } from "react";
import { Ceremonies } from "./Ceremonies";
import { CeremonyKinds } from "./CeremonyKinds";
import { screenFor } from "./clientErrors";
import { EnvBanner } from "./EnvBanner";
import { GuestTextPreview } from "./guest/GuestTextPreview";
import { Home } from "./Home";
import { HouseholdHistory } from "./HouseholdHistory";
import { HouseholdDetail, Households } from "./Households";
import { IdProofs } from "./IdProofs";
import { LinkLanding } from "./LinkLanding";
import { MyAccess } from "./MyAccess";
import { Overrides } from "./Overrides";
import { People } from "./People";
import { RsvpAccessAdmin } from "./RsvpAccess";
import { ScheduleChanges } from "./ScheduleChanges";
import { Settings } from "./Settings";
import { Setup } from "./Setup";
import { Shell } from "./Shell";
import { SignIn } from "./SignIn";
import { ErrorBoundary } from "./SomethingWentWrong";
import { ThisPhone } from "./ThisPhone";
import { Translations } from "./Translations";
import { UpdateBanner } from "./UpdateBanner";
import { usePath } from "./router";

// Screens by name; the route table (path -> name) is screens.json, which error reports name
// screens by (#149). `/` is the signed-in home, `/status` the system status page; any other path shows home.
// `/ceremonies[/new|/<id>[/propose]]`, `/schedule-changes[/<id>]` and `/households[/<id>[/history]]` name their screen by the first segment.
const SCREENS: Record<string, () => ReactNode> = {
  "link-household": () => <LinkLanding />, // the Magic Link landings, `/h#<token>` and `/g#<token>`
  "link-guest": () => <LinkLanding />,
  "sign-in": () => <SignIn />,
  status: () => <Shell />,
  people: () => <People />,
  "my-access": () => <MyAccess />,
  "rsvp-access": () => <RsvpAccessAdmin />,
  "id-proofs": () => <IdProofs />,
  settings: () => <Settings />,
  overrides: () => <Overrides />,
  setup: () => <Setup />,
  "ceremony-kinds": () => <CeremonyKinds />,
  translations: () => <Translations />,
  "this-phone": () => <ThisPhone />,
  // Guest pages sit in their own frame (language, fonts), never in the staff chrome.
  "guest-text": () => <GuestTextPreview />, // dev only: Guest text through the translation layer
};

/** `/households`, `/households/<id>` and `/households/<id>/history` (Manage Households). */
function HouseholdsScreen({ path }: { path: string }) {
  if (path === "/households") return <Households />;
  if (path.endsWith("/history")) return <HouseholdHistory key={path} id={path.slice("/households/".length, -"/history".length)} />;
  return <HouseholdDetail key={path} id={path.slice("/households/".length)} />;
}

// Guest pages never show the Update banner (#259): installing is never something a Guest thinks about.
const GUEST_SCREENS = new Set(["link-household", "link-guest", "guest-text"]);

/** Every screen sits under the environment banner, inside the error boundary ("Something went wrong"). */
export function App() {
  const path = usePath();
  const name = screenFor(path);
  const screen =
    name === "ceremonies" ? () => <Ceremonies path={path} />
    : name === "schedule-changes" ? () => <ScheduleChanges path={path} />
    : name === "households" ? () => <HouseholdsScreen path={path} />
    : SCREENS[name] ?? (() => <Home />);
  return (
    <>
      <EnvBanner />
      {!GUEST_SCREENS.has(name) && <UpdateBanner />}
      <ErrorBoundary>{screen()}</ErrorBoundary>
    </>
  );
}
