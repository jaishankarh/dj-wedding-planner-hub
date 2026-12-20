import type { ReactNode } from "react";
import { screenFor } from "./clientErrors";
import { EnvBanner } from "./EnvBanner";
import { Home } from "./Home";
import { IdProofs } from "./IdProofs";
import { LinkLanding } from "./LinkLanding";
import { MyAccess } from "./MyAccess";
import { Overrides } from "./Overrides";
import { People } from "./People";
import { RsvpAccessAdmin } from "./RsvpAccess";
import { Settings } from "./Settings";
import { Shell } from "./Shell";
import { SignIn } from "./SignIn";
import { ErrorBoundary } from "./SomethingWentWrong";
import { usePath } from "./router";

// Screens by name; the route table (path -> name) is screens.json, which error reports name
// screens by (#149). `/` is the signed-in home, `/status` the system status page; any other path shows home.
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
};

/** Every screen sits under the environment banner, inside the error boundary ("Something went wrong"). */
export function App() {
  const path = usePath();
  const screen = SCREENS[screenFor(path)] ?? (() => <Home />);
  return (
    <>
      <EnvBanner />
      <ErrorBoundary>{screen()}</ErrorBoundary>
    </>
  );
}
