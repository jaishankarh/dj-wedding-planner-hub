import { Ceremonies } from "./Ceremonies";
import { CeremonyKinds } from "./CeremonyKinds";
import { EnvBanner } from "./EnvBanner";
import { GuestTextPreview } from "./guest/GuestTextPreview";
import { Home } from "./Home";
import { HouseholdHistory } from "./HouseholdHistory";
import { HouseholdDetail, Households } from "./Households";
import { IdProofs } from "./IdProofs";
import { MyAccess } from "./MyAccess";
import { Overrides } from "./Overrides";
import { People } from "./People";
import { RsvpAccessAdmin } from "./RsvpAccess";
import { ScheduleChanges } from "./ScheduleChanges";
import { Settings } from "./Settings";
import { Setup } from "./Setup";
import { Shell } from "./Shell";
import { SignIn } from "./SignIn";
import { Translations } from "./Translations";
import { usePath } from "./router";

/** Screens: `/` signed-in home, `/sign-in`, `/status` (the system status page), `/people`, `/settings`, `/overrides` (Super Admin), `/households`, `/households/<id>` and `/households/<id>/history` (Manage Households), `/setup` (the Setup Panel), `/ceremonies[/new|/<id>[/propose]]`, `/ceremony-kinds`, `/schedule-changes[/<id>]`, `/translations` (Edit Translations), `/dev/guest-text` (dev only: Guest text through the translation layer). Every one sits under the environment banner. */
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
      {path === "/sign-in" ? <SignIn /> : path === "/status" ? <Shell /> : path === "/people" ? <People /> : path === "/my-access" ? <MyAccess /> : path === "/rsvp-access" ? <RsvpAccessAdmin /> : path === "/id-proofs" ? <IdProofs /> : path === "/households" ? <Households /> : path.startsWith("/households/") && path.endsWith("/history") ? <HouseholdHistory key={path} id={path.slice("/households/".length, -"/history".length)} /> : path.startsWith("/households/") ? <HouseholdDetail key={path} id={path.slice("/households/".length)} /> : path === "/settings" ? <Settings /> : path === "/overrides" ? <Overrides /> : path === "/setup" ? <Setup /> : path === "/ceremony-kinds" ? <CeremonyKinds /> : path === "/schedule-changes" || path.startsWith("/schedule-changes/") ? <ScheduleChanges path={path} /> : path === "/ceremonies" || path.startsWith("/ceremonies/") ? <Ceremonies path={path} /> : path === "/translations" ? <Translations /> : <Home />}
    </>
  );
}
