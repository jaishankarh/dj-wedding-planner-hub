import { EnvBanner } from "./EnvBanner";
import { Home } from "./Home";
import { HouseholdDetail, Households } from "./Households";
import { IdProofs } from "./IdProofs";
import { MyAccess } from "./MyAccess";
import { People } from "./People";
import { RsvpAccessAdmin } from "./RsvpAccess";
import { Shell } from "./Shell";
import { SignIn } from "./SignIn";
import { usePath } from "./router";

/** Screens: `/` signed-in home, `/sign-in`, `/status` (the system status page), `/people` (Super Admin),
 * `/households` and `/households/<id>` (Manage Households). Every one sits under the environment banner. */
export function App() {
  const path = usePath();
  return (
    <>
      <EnvBanner />
      {path === "/sign-in" ? <SignIn /> : path === "/status" ? <Shell /> : path === "/people" ? <People /> : path === "/my-access" ? <MyAccess /> : path === "/rsvp-access" ? <RsvpAccessAdmin /> : path === "/id-proofs" ? <IdProofs /> : path === "/households" ? <Households /> : path.startsWith("/households/") ? <HouseholdDetail key={path} id={path.slice("/households/".length)} /> : <Home />}
    </>
  );
}
