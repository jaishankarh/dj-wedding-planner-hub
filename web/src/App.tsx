import { Ceremonies } from "./Ceremonies";
import { CeremonyKinds } from "./CeremonyKinds";
import { EnvBanner } from "./EnvBanner";
import { Home } from "./Home";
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
import { usePath } from "./router";

/** Screens: `/` signed-in home, `/sign-in`, `/status` (the system status page), `/people`, `/settings`, `/overrides` (Super Admin), `/setup` (the Setup Panel), `/ceremonies[/new|/<id>[/propose]]`, `/ceremony-kinds`, `/schedule-changes[/<id>]`. Every one sits under the environment banner. */
export function App() {
  const path = usePath();
  return (
    <>
      <EnvBanner />
      {path === "/sign-in" ? <SignIn /> : path === "/status" ? <Shell /> : path === "/people" ? <People /> : path === "/my-access" ? <MyAccess /> : path === "/rsvp-access" ? <RsvpAccessAdmin /> : path === "/id-proofs" ? <IdProofs /> : path === "/settings" ? <Settings /> : path === "/overrides" ? <Overrides /> : path === "/setup" ? <Setup /> : path === "/ceremony-kinds" ? <CeremonyKinds /> : path === "/schedule-changes" || path.startsWith("/schedule-changes/") ? <ScheduleChanges path={path} /> : path === "/ceremonies" || path.startsWith("/ceremonies/") ? <Ceremonies path={path} /> : <Home />}
    </>
  );
}
