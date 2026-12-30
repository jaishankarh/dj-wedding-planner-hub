import { useEffect, type ReactNode } from "react";
import { CardQrSetup } from "./card/CardQrSetup";
import { BulkSend } from "./BulkSend";
import { Ceremonies } from "./Ceremonies";
import { CeremonyKinds } from "./CeremonyKinds";
import { DeletionRequests } from "./DeletionRequests";
import { screenFor } from "./clientErrors";
import { flush } from "./dispatch/outbox";
import { EnvBanner } from "./EnvBanner";
import { GuestTextPreview } from "./guest/GuestTextPreview";
import { LinkPage } from "./guest/LinkPage";
import { HealthNotes, HealthNoteViews } from "./HealthNotesScreens";
import { HelpNumberSetup } from "./HelpNumberSetup";
import { PrivacyPage } from "./guest/PrivacyPage";
import { HomeScreen } from "./HomeScreen";
import { HotPeriods } from "./HotPeriods";
import { HouseholdHistory } from "./HouseholdHistory";
import { HouseholdDetail, Households } from "./Households";
import { AcceptanceDetail, AcceptanceQueue } from "./AcceptanceQueue";
import { CircleHousehold, MyCircle } from "./Circle";
import { IdProofs } from "./IdProofs";
import { Imports } from "./Imports";
import { MyAccess } from "./MyAccess";
import { Overrides } from "./Overrides";
import { People } from "./People";
import { QuotaUsage } from "./Quotas";
import { MyProposals, ProposalDetail, ProposeHousehold } from "./Proposals";
import { RsvpAccessAdmin } from "./RsvpAccess";
import { RsvpSummary } from "./RsvpSummary";
import { ScheduleChanges } from "./ScheduleChanges";
import { SendingAccountSettings } from "./SendingAccount";
import { HeadcountRates } from "./Headcounts";
import { SendRun } from "./SendRun";
import { SendingProgress, SendingProgressHouseholds } from "./SendingProgress";
import { Settings } from "./Settings";
import { Hotels } from "./Hotels";
import { Places } from "./Places";
import { VehicleTypes, Vendors } from "./Vendors";
import { Setup } from "./Setup";
import { Shell } from "./Shell";
import { SignIn } from "./SignIn";
import { ErrorBoundary } from "./SomethingWentWrong";
import { ThisPhone } from "./ThisPhone";
import { Translations } from "./Translations";
import { TriageInbox, TriageReply } from "./Triage";
import { UpdateBanner } from "./UpdateBanner";
import { usePath } from "./router";
import { InvitationMessageSettings } from "./invitation-message/InvitationMessageSettings";

// Screens by name; the route table (path -> name) is screens.json, which error reports name
// screens by (#149). `/` is the signed-in home (the public page when signed out), `/status` the system status page; any other path shows home.
// `/ceremonies[/new|/<id>[/propose]]`, `/schedule-changes[/<id>]`, `/households[/<id>[/history]]` and `/triage[/<id>]` name their screen by the first segment.
const SCREENS: Record<string, () => ReactNode> = {
  "link-household": () => <LinkPage />, // the link pages, `/h#<token>` and `/g#<token>` (Spec 4.3)
  "link-guest": () => <LinkPage />,
  "sign-in": () => <SignIn />,
  privacy: () => <PrivacyPage />, // public, signed out or in (#378)
  status: () => <Shell />,
  people: () => <People />,
  "my-access": () => <MyAccess />,
  "rsvp-access": () => <RsvpAccessAdmin />,
  "rsvp-summary": () => <RsvpSummary />, // `/rsvp`: who is coming (Spec 4.3, #199)
  "id-proofs": () => <IdProofs />,
  settings: () => <Settings />,
  "settings-email": () => <SendingAccountSettings />,
  "settings-headcounts": () => <HeadcountRates />,
  overrides: () => <Overrides />,
  "quota-usage": () => <QuotaUsage />,
  "deletion-requests": () => <DeletionRequests />, // Handle Deletion Requests (Spec 4.1)
  "send-run": () => <SendRun />, // Send to Circle (#217)
  "sending-progress": () => <SendingProgress />, // Manage Invitations (#218)
  "sending-progress-households": () => <SendingProgressHouseholds />,
  imports: () => <Imports />, // `/imports`: Import Households (Spec 2.3)
  setup: () => <Setup />,
  "ceremony-kinds": () => <CeremonyKinds />,
  "help-number": () => <HelpNumberSetup />,
  "card-qr": () => <CardQrSetup />,
  "hot-periods": () => <HotPeriods />,
  "invitation-message": () => <InvitationMessageSettings />,
  translations: () => <Translations />,
  "health-notes": () => <HealthNotes />,
  "health-note-views": () => <HealthNoteViews />,
  vendors: () => <Vendors />,
  "vehicle-types": () => <VehicleTypes />,
  hotels: () => <Hotels />,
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

/** `/proposals` (My proposals), `/proposals/new` and `/proposals/<id>` (Propose Households). */
function ProposalsScreen({ path }: { path: string }) {
  if (path === "/proposals") return <MyProposals />;
  if (path === "/proposals/new") return <ProposeHousehold />;
  return <ProposalDetail key={path} id={path.slice("/proposals/".length)} />;
}

/** `/acceptance-queue` and `/acceptance-queue/<id>` (Accept Households or Accept for Anyone). */
function AcceptanceScreen({ path }: { path: string }) {
  if (path === "/acceptance-queue") return <AcceptanceQueue />;
  return <AcceptanceDetail key={path} id={path.slice("/acceptance-queue/".length)} />;
}

/** `/circle` (My Circle) and `/circle/<id>` (a Circle Household, Fix Contacts). */
function CircleScreen({ path }: { path: string }) {
  if (path === "/circle") return <MyCircle />;
  return <CircleHousehold key={path} id={path.slice("/circle/".length)} />;
}

/** `/triage` (the Triage Inbox) and `/triage/<id>` (one Reply), Handle Replies. */
function TriageScreen({ path }: { path: string }) {
  if (path === "/triage") return <TriageInbox />;
  return <TriageReply key={path} id={path.slice("/triage/".length)} />;
}

// Guest pages never show the Update banner (#259): installing is never something a Guest thinks about.
const GUEST_SCREENS = new Set(["link-household", "link-guest", "guest-text", "privacy"]);

/** Every screen sits under the environment banner, inside the error boundary ("Something went wrong"). */
export function App() {
  const path = usePath();
  const name = screenFor(path);
  // A Personal send tapped while offline is recorded on the next screen load (Spec 4.4).
  useEffect(() => {
    if (GUEST_SCREENS.has(name)) return;
    flush();
    window.addEventListener("online", flush);
    return () => window.removeEventListener("online", flush);
  }, [name, path]);
  const screen =
    name === "ceremonies" ? () => <Ceremonies path={path} />
    : name === "places" ? () => <Places path={path} />
    : name === "bulk-send" ? () => <BulkSend path={path} />
    : name === "schedule-changes" ? () => <ScheduleChanges path={path} />
    : name === "households" ? () => <HouseholdsScreen path={path} />
    : name === "proposals" ? () => <ProposalsScreen path={path} />
    : name === "circle" ? () => <CircleScreen path={path} />
    : name === "acceptance-queue" ? () => <AcceptanceScreen path={path} />
    : name === "triage" ? () => <TriageScreen path={path} />
    : SCREENS[name] ?? (() => <HomeScreen />);
  return (
    <>
      <EnvBanner />
      {!GUEST_SCREENS.has(name) && <UpdateBanner />}
      <ErrorBoundary>{screen()}</ErrorBoundary>
    </>
  );
}
