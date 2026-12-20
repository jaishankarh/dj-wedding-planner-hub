import { EnvBanner } from "./EnvBanner";
import { GuestTextPreview } from "./guest/GuestTextPreview";
import { Home } from "./Home";
import { IdProofs } from "./IdProofs";
import { MyAccess } from "./MyAccess";
import { Overrides } from "./Overrides";
import { People } from "./People";
import { RsvpAccessAdmin } from "./RsvpAccess";
import { Settings } from "./Settings";
import { Shell } from "./Shell";
import { SignIn } from "./SignIn";
import { Translations } from "./Translations";
import { usePath } from "./router";

/** Screens: `/dev/guest-text` (dev only: Guest text through the translation layer), `/` signed-in home, `/sign-in`, `/status` (the system status page), `/people`, `/settings`, `/overrides` (Super Admin), `/translations` (Edit Translations). Every one sits under the environment banner. */
export function App() {
  const path = usePath();
  // Guest pages sit in their own frame (language, fonts), never in the staff chrome.
  if (path === "/dev/guest-text") return (
    <>
      <EnvBanner />
      <GuestTextPreview />
    </>
  );
  return (
    <>
      <EnvBanner />
      {path === "/sign-in" ? <SignIn /> : path === "/status" ? <Shell /> : path === "/people" ? <People /> : path === "/my-access" ? <MyAccess /> : path === "/rsvp-access" ? <RsvpAccessAdmin /> : path === "/id-proofs" ? <IdProofs /> : path === "/settings" ? <Settings /> : path === "/overrides" ? <Overrides /> : path === "/translations" ? <Translations /> : <Home />}
    </>
  );
}
