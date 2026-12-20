import { EnvBanner } from "./EnvBanner";
import { Home } from "./Home";
import { IdProofs } from "./IdProofs";
import { LinkLanding } from "./LinkLanding";
import { MyAccess } from "./MyAccess";
import { People } from "./People";
import { RsvpAccessAdmin } from "./RsvpAccess";
import { Shell } from "./Shell";
import { SignIn } from "./SignIn";
import { usePath } from "./router";

/** Screens: `/` signed-in home, `/sign-in`, `/status` (the system status page), `/people` (Super Admin), and the Magic Link landing `/h#<token>` and `/g#<token>`. Every one sits under the environment banner. */
export function App() {
  const path = usePath();
  return (
    <>
      <EnvBanner />
      {path === "/h" || path === "/g" ? <LinkLanding /> : path === "/sign-in" ? <SignIn /> : path === "/status" ? <Shell /> : path === "/people" ? <People /> : path === "/my-access" ? <MyAccess /> : path === "/rsvp-access" ? <RsvpAccessAdmin /> : path === "/id-proofs" ? <IdProofs /> : <Home />}
    </>
  );
}
