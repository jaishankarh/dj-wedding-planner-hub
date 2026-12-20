import { EnvBanner } from "./EnvBanner";
import { Home } from "./Home";
import { HouseholdHistory } from "./HouseholdHistory";
import { HouseholdDetail, Households } from "./Households";
import { IdProofs } from "./IdProofs";
import { MyAccess } from "./MyAccess";
import { Overrides } from "./Overrides";
import { People } from "./People";
import { RsvpAccessAdmin } from "./RsvpAccess";
import { Settings } from "./Settings";
import { Shell } from "./Shell";
import { SignIn } from "./SignIn";
import { usePath } from "./router";

/** Screens: `/` signed-in home, `/sign-in`, `/status` (the system status page), `/people`, `/settings`, `/overrides` (Super Admin),
 * `/households`, `/households/<id>` and `/households/<id>/history` (Manage Households). Every one sits under the environment banner. */
export function App() {
  const path = usePath();
  return (
    <>
      <EnvBanner />
      {path === "/sign-in" ? <SignIn /> : path === "/status" ? <Shell /> : path === "/people" ? <People /> : path === "/my-access" ? <MyAccess /> : path === "/rsvp-access" ? <RsvpAccessAdmin /> : path === "/id-proofs" ? <IdProofs /> : path === "/households" ? <Households /> : path.startsWith("/households/") && path.endsWith("/history") ? <HouseholdHistory key={path} id={path.slice("/households/".length, -"/history".length)} /> : path.startsWith("/households/") ? <HouseholdDetail key={path} id={path.slice("/households/".length)} /> : path === "/settings" ? <Settings /> : path === "/overrides" ? <Overrides /> : <Home />}
    </>
  );
}
