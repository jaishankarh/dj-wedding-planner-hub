# Wedding Planner Hub

The shared language for planning one Indian wedding across both families: who is invited, how they are invited, who is coming to what, how they travel and stay, and which family carries which cost.

## People & Households

**Household**:
A family or group invited together, reached through one or more Contacts, with its own Household Link. Exists only once an Admin has accepted it.
_Avoid_: Party, family, group

**Guest**:
One person in a Household. May be pre-listed by the planners, added by the Household itself (trusted as attending immediately), or added by an Admin on a guest's behalf.
_Avoid_: Attendee, invitee

**Age Group**:
Per Guest, worked out from their birth date or stated age as of the first Ceremony (today while it is Date to be announced): **Adult** (18+), **Teen** (13–17), **Child** (5–12) or **Infant** (under 5); band edges are Super Admin settings. A Guest with neither is treated as an Adult. Teens, Children and Infants are **minors**.

**Diet**:
Per Guest: Veg, Non-veg or Jain.

**Food Need**:
Per Guest, any of: No sugar, Low salt, Satvik (no onion or garlic), Vegan. Reaches caterers only as counts.

**Access Need**:
Per Guest, any of: Wheelchair, Can't manage stairs, Needs help walking. Steers rooms and cabs and shows on Coordinators' pickup lists.

**Health Note**:
An optional, consented note that a Guest is Diabetic, has High BP or another condition. Entered by the Guest, or on their behalf by an Enter RSVPs holder after reading them the Health Note consent. Seen only by holders of View Health Notes, each look recorded as a Health Note view; withdrawable at any time, and purged with ID Proofs after the wedding. Never part of a Headcount.

**Health Note view**:
One staff person's look at one Guest's Health Note, on the Guest's page or in the Health Notes list, recorded with who and when and readable by the Super Admin.
_Avoid_: audit entry, access event.

**Contact**:
One way to reach a Household: a phone number (WhatsApp, Signal or Telegram), an email address or a postal address. One Contact can belong to several Households, e.g. a son handling his parents' family as well as his own.
_Avoid_: Phone, primary contact

**Household Size Cap**:
The most Guests a Household may hold, including people it adds itself. A hard limit set by the Super Admin (default 8).
_Avoid_: Seat limit

**Side**:
Which family a Guest belongs to: the Bride's or the Groom's.

**Household history**:
The permanent record of every change to a Household, its Contacts and its Guests: who, how (typed in, by phone, in person, from the family's list), when, and what changed from what to what. Kept in the database, never in logs.
_Avoid_: Audit log, activity log

**Home location**:
An optional pin (latitude and longitude) for where a Household lives, taken from a pasted Google Maps long link or typed coordinates, never by asking Google; Spec 6.1's place search can set it too. For later travel and cab pickups. Treated like an address: staff-only, never logged. Not a Place: it belongs to the Household and is not shared by Required Legs.
_Avoid_: Home Place, geo-tag, address pin

**Staff Note**:
A short (at most 200 characters), staff-only note on a Guest for practical arrangements, e.g. travels with a helper, prefers lower berth. Seen only by holders of Manage Households and never logged or sent to Vendors. Not for diagnoses, which are Health Notes.
_Avoid_: Comment, remark, medical note

## Planning & Roles

**Role**:
A named bundle of default Permissions: Super Admin, Admin, Inviter, Coordinator or Guest. Apart from the Super Admin, no Role carries cost access or ID Proof access by itself. Each Role's bundle is its **Role default bundle**: the everyday abilities registered for it in the Permission registry.

**Super Admin**:
The one person who sets the planning rules (Invitation Quotas, the Household Size Cap, who holds which Role and Permission) and who can do everything: they hold every Permission without being granted it.

**Admin**:
A family member who accepts proposals and manages guests, Invitations and bookings for everyone. Requests travel and stay help on Guests' behalf, but approves it only if granted Approve Travel & Stay.

**Inviter**:
A family member who proposes the Households they want invited and, once accepted, sends those Invitations personally. Reports to exactly one Admin. Sees only their Circle.

**Reach**:
The Households a staff person can see and act on for a Permission: every accepted Household for a holder of Reach every Household, otherwise their Circle. Answered only by the one staff access check; a Household outside it answers "not found", exactly like one that doesn't exist. Proposed, Rejected and Withdrawn Households are in nobody's Reach.
_Avoid_: visibility scope, my Households

**Reporting Admin**:
The one active Admin an Inviter reports to. Set when the Inviter is added and changed by the Super Admin; an Admin who still has active Inviters can't lose the Admin Role or be deactivated until they are reassigned. Other Roles have none.
_Avoid_: Manager, supervisor

**Circle**:
The Households an Inviter can see and send to: their own Household, every Household accepted under them, and any others an Admin or the Super Admin adds. For each one, the Inviter can fix Contacts and see Invitation Dispatch and RSVP status (who attends which Ceremony), and any Declined Assistance Requests of Households they are the Proposer of. They never see bookings, costs or ID Proofs, and see other travel, stay and transfer needs only if they hold Enter RSVPs.
_Avoid_: My guests, my list

**Contact correction**:
An Inviter's fix, addition or removal of a Contact of a Household in their Circle, with Fix Contacts. Stored with who, when, the Household, the Contact and the old and new value; Admins and the Super Admin read it on the Household; never written to logs.
_Avoid_: Edit history, change log

**Coordinator**:
A field helper handling pickups, arrivals and check-ins at their Posts, or escorting a Travel Group. Sees the Guests due through their Posts with their Access Needs and bookings, Health Notes only with View Health Notes, and never costs or ID Proofs.

**Post**:
A Coordinator's assignment to one Place for a time window, e.g. Chennai Central on 14 Feb, 06:00–14:00, covering every Guest due through that Place then. Assigned by Admins; a Coordinator may hold several. A Coordinator may also be assigned to escort a Travel Group.
_Avoid_: Shift, station, duty

**Permission**:
One specific thing a person may do. Cost Permissions (view costs, record Expenses, set Bearing Side, view Settlement), Bulk Send and **Approve Travel & Stay** are granted to individuals by the Super Admin; **Enter RSVPs** is held or requested as the Super Admin configures; **View ID Proofs** is granted by an Admin, for chosen hotels or for all; **Manage Setup** (the Setup Panel) and **View Developer Docs** (the developer manual, runbook and decision records on the docs site) are granted by the Super Admin. All are given one person at a time, independent of Role. The Super Admin holds them all. Every Permission is listed once in the **Permission registry** (name, group, description, who may grant it, scope, Role defaults); Super Admin Override is not in it.

**View Health Notes**:
The Permission to see Health Notes, granted only by the Super Admin; every view is logged.

**Grant**:
One Permission given to one person by someone allowed to give it, with an optional short note. It ends by **revocation**, never deletion, so the **Grant history** (who, what, when, note, and whether it was direct or came via an approved request) is permanent. Granting a Permission the person's Role already carries, or one they already hold, is refused.
_Avoid_: Assignment, role upgrade

**Super Admin Override**:
The Super Admin changing a value anyone else set. The value becomes read-only to everyone else, marked as set by the Super Admin, until the Super Admin lifts the override. Not a Permission: no one else can ever hold it. It is a deliberate action: the Super Admin's ordinary edits don't lock anything. The Super Admin may change an overridden value again without lifting it. To **Lift** an override is the Super Admin ending it: the value stays as it is (the earlier one is not put back) and becomes editable again by whoever normally may edit it. Every override, change and lift is kept in the override history.

**Override registry**:
Every value the Super Admin can override, listed once with its plain-English label, how it is read and set, and the routes that write it. A value not in it can't be overridden. The first is a person's View ID Proofs; later slices add theirs (approvals, bookings, Bearing Sides, Headcounts, Exclusions, Expense amounts).

**Enter RSVPs**:
The Permission to record attendance, ages, minors' details and Health Notes on a Household's behalf, e.g. for an elderly relative on the phone, and to see its travel, stay and transfer answers. Staff can't enter or change those three yet: only the Household can, on its link. What a holder records is marked with who entered it and how, and the Household's own later answers win. Without it, an Inviter can record attendance only.

**Edit Translations**:
The Permission to correct the Kannada, Tamil and Hindi wording Guests read, on the translation edit screen. Every Admin, Inviter and Coordinator holds it by default; the Super Admin chooses which Roles do, and grants it to anyone else.

**Edit Legal Translations**:
The Permission to correct the translated wording of the Privacy Notice and consents (strings marked legal). In no Role's default; the Super Admin holds it and may grant it. A correction doesn't make a new wording version and asks nobody again.

**Record Attendance**:
The Permission to see who is coming and to record attendance on a Household's behalf, for Households within reach. Admins and Inviters hold it from the start; it covers attendance only, never needs, bookings or costs.

**Enter RSVPs Request**:
An Admin's or Inviter's (or a named person's) short written ask to hold Enter RSVPs, decided by the Super Admin: Requested, then Approved (which grants the Permission at once, recorded as via request with the reason) or Declined (with an optional note the person sees). Who may ask, and which Roles hold Enter RSVPs by default (initially Admins and Inviters), are the Super Admin's rules. A holder or someone with a request waiting cannot ask again; after a Decline, or after the Super Admin revokes it, they can.
_Avoid_: access request, permission request

**Approve Travel & Stay**:
The Permission to approve or decline Assistance Requests, granted and revoked only by the Super Admin.

**Proposer**:
The person a Household was accepted under, whose Invitation Quota it counts against: an Inviter, an Admin or the Super Admin. Follows up with that Household, including working out a solution when one of its Assistance Requests is Declined. An Admin with Manage Circles (and the Super Admin) can change it, for example when an Inviter is deactivated or hands over; the new Proposer must be an active person who may propose, and their Invitation Quota is checked (`409 over_quota`). The change is in the planning history.

**Own Household**:
The one Household an Admin marks as an Inviter's own family, so it is in their Circle even though someone else proposed it. At most one is live per Inviter; marking another replaces it. Shown on My Circle as "Your own Household".

**Proposed Household**:
A Household put forward by an Inviter or Admin that has not been accepted yet. Nothing can be sent to it. Proposals sharing a phone number or email address with another live Proposed Household are merged into it, showing every proposer (names and postal addresses never merge). Exceptions: a match with an **accepted** Household is never merged (the Admin joins the proposer to it or accepts the proposal as separate), and an Admin can split a merged one back into two.
_Avoid_: Draft guest, pending invite

**Acceptance**:
An Admin approving a Proposed Household, turning it into a Household.

**Acceptance Queue**:
The Proposed Households a person may accept or reject: with Accept Households those of the Inviters who currently report to them and their own; with Accept for Anyone (the Super Admin, or one person the Super Admin grants it to) every one. Oldest first.
_Avoid_: inbox, approvals list

**Rejection**:
An Admin declining a Proposed Household, with an optional note its proposers see. It stops counting against any Quota; the family can be proposed again, and the next acceptor sees the earlier Rejection.
_Avoid_: denial, refusal

**Invitation Quota**:
How many Households (not people) one proposer may put forward, set by the Super Admin. Every proposer has one, Admins and the Super Admin included; Coordinators have none, and 0 means may not propose. A Household counts once, against whoever it was accepted under. Each proposing Role has a **Default Quota** (20 Households at first) that its people start with; a person's own Quota, set by the Super Admin, replaces it until cleared, and survives a change between proposing Roles. Lowering a Quota removes no Household; it only stops further proposals. The **worst case** is every active proposer's Quota added up, times the Household Size Cap: the ceiling given to venues and caterers.

## Ceremonies & Invitations

**Ceremony**:
One scheduled event with its own date, venue and city. Several may fall on one day, across cities. Its city is pre-filled from its Ceremony Kind. Its date, venue and city are its **schedule**, which only the Super Admin sets or changes, through a Schedule Change. Until a date is set it is **Date to be announced**; it can still be invited to and attended, but its travel and stay questions wait for the date. A Ceremony is **dated** once it has a date (a venue still to be announced doesn't matter). Its schedule may also carry an optional **start time** (Indian Standard Time; no end time).
_Avoid_: Function, event

**Ceremony Update**:
A Household-level Guest Notice telling Households already sent an Invitation to a Ceremony that its schedule has been set or changed, with the Household Link and any updated Ceremony Asset. Not a new Invitation. Emailed automatically when the Super Admin confirms the Schedule Change; every Household it did not reach (no email, bounced, postal only) stays marked as needing one until it is sent from a Notice Run or marked done.

**Schedule Change**:
Setting or changing a Ceremony's date, venue or city, including setting its first date. Anyone holding Manage Setup, and any Admin, may propose one; only the Super Admin confirms it, seeing how many Households it reaches before the Ceremony Updates go out. It is **Proposed** while it waits for the Super Admin (at most one per Ceremony) and **Confirmed** once the Super Admin applies it; confirmed ones are the Ceremony's schedule history. Its **reach** is the number of Households already sent an Invitation to the Ceremony: the people a confirmed change will need to tell.
_Avoid_: Reschedule, date change

**Ceremony Kind**:
What sort of Ceremony it is, with a default city that only the Super Admin can change: **Marriage** (the wedding rituals, including pre-wedding rituals such as Haldi and Mehendi) defaults to Bengaluru; **Reception & Party** (the reception and other parties) defaults to Puducherry. Which Kind each Ceremony belongs to is also a setting.

**Ceremony Asset**:
An externally designed card, image or short video for one Ceremony. Links to things hosted elsewhere, such as a photo album or a live stream, are not Ceremony Assets. Uploaded by staff holding Manage Invitations (kind Card, Image or Video; PDF, JPEG, PNG or WebP, or a short MP4, each at most 4 MB, through the API; ADR-033) into the public bucket, and checked before it exists. Bigger media go in as External Links. Its **public address** is permanent and unguessable (`/ceremony-assets/<128-bit id>/<name>` on the wedding domain, never reused, anyone with it can open the file, so it must hold no Guest's personal details; ADR-032). An old *uploading* or *failed* leftover has no address in use and is listed for staff to remove.

**Shared by default**:
The one Ceremony Asset per Ceremony and language (any language counts as its own) that the send screens pre-select. An Admin marks it; marking another asset in the same language takes the mark off the old one. A Retired Asset can't be Shared by default.

**Retired asset**:
A Ceremony Asset an Admin has taken out of use (usually replaced by a newer card). It is hidden from every picker and send screen but listed for staff under Retired, and its public address keeps working so messages already sent still open; an Admin can restore it. Different from deleting its file, which only the Super Admin can do and which makes links already sent stop working within the hour.

**External Link**:
An address (absolute `https`, up to 2,000 characters) a Ceremony carries for something hosted elsewhere: at most one **Photo Album** and one **Live Stream** per Ceremony. An Admin sets, changes and clears them; the app stores and shows them but never fetches, previews or checks them. Not a Ceremony Asset.
_Avoid_: Ceremony Link, media link

**Invitation**:
Who is asked to a Ceremony: either a **Household Invitation** (every Guest in the Household minus any Exclusions) or an **Individual Invitation** (one named Guest only). Every Guest added to a Household later, by staff or by the Household itself, is covered by its Household Invitations at once (minus their own Exclusions), never by anyone's Individual Invitation. One Guest is invited to a Ceremony for one reason at a time: an Individual Invitation can't be made for a Guest the Household Invitation covers or who is Excluded, and an Exclusion can't be made for a Guest with an Individual Invitation. Only accepted Households can be invited, and a removed Household or Guest is never invited.

**Default Invitation**:
A Ceremony every Household accepted from then on is automatically invited to, through a Household Invitation. Turning it off uninvites no one.
_Avoid_: auto-invite, open Ceremony

**Exclusion**:
A named Guest left out of a Household Invitation to one Ceremony, e.g. the men of a family from a women-only Haldi. It ends with its Household Invitation. A Guest added after an Invitation that has Exclusions is flagged **added after the Invitation** until an Admin has looked.

**Channel**:
A way an Invitation reaches a Household: Email, WhatsApp, Signal, Telegram, Hand Delivery or Post/Courier.
_Avoid_: Medium, method

**Preferred Language**:
The language a Household reads best: English, Kannada, Tamil or Hindi. Its Household Link, Guest Links and the messages sent to it use that language; anyone on the link can switch it. Staff screens are English only.

**Catalogue**:
The English source of every fixed Guest-facing string (labels, help, errors, message templates), each with a key, a note on where it appears and named placeholders for anything that comes from data. Guest pages and Guest messages take their words only from it; each string is machine-translated once into Kannada, Tamil and Hindi, and shows in English until it is.
_Avoid_: String table, locale file, i18n file

**Translation Correction**:
A staff member's fix to the machine translation of one string in one language. It wins over the machine translation, survives later re-translation, is flagged for a second look if the English later changes, and can be put back to the machine translation. Every correction is kept with who made it and when.
_Avoid_: Override, manual translation, review

**Preferred Channel**:
The Channel a Household is best reached on; the default suggestion when sending.

**Invitation Dispatch**:
One sending of an accepted Household's Invitation, recording the Guest it was for when it carried a Guest Link, its Channel, its mode, who sent it, what was sent and its status. **Personal** mode opens the sender's own app with the message already filled in, and the sender presses Send (everyone's default and the only mode for WhatsApp, Signal and Telegram; logged on tap, not confirmable; **Opened**, or **Not sent** once the sender says they didn't). **Bulk** mode sends from the Sending Account (Email only; Bulk Send Permission only; Queued, Handed over, Delivered, Bounced, Complained, Failed or Cancelled).

**Bouncing** (email Contact):
An email address the Wedding domain's delivery reports say permanently rejects mail. Bulk email skips it until it is corrected, and its Household needs a Personal send. An address marked as spam is **complained** and skipped the same way. A Gmail Sending Account reports neither.
_Avoid_: Dead, invalid, blocked

**Unsubscribed** (email Contact):
An address whose person used the unsubscribe link or button on a Bulk Invitation from the Wedding domain. Amazon SES keeps that record and the app copies it: Bulk email skips the address and its Household needs a Personal send. Sign-in codes and welcome emails still go. It ends only if the person subscribes again on SES's page.
_Avoid_: Opted out, blocked, suppressed

**Bulk Run**:
One Bulk send: a holder of Bulk Send chooses accepted Households and confirms, which makes one Bulk Invitation Dispatch and one Email Queue entry per email Contact not yet sent to. It never replaces a link already sent: a Guest already sent their link is left out; after Guest Links only it writes only to those still left to reach; and once a Household Link has gone, by any Channel, so is the whole Household, except an invited adult's own email added after that send, which gets their Guest Link. With "send again" every address is included. A Contact owned by an invited adult gets that Guest's Guest Link, any other the Household Link. It records who started it, when, its filters, its counts and the Sending Account, and can be **cancelled**: its still-waiting emails are withdrawn.
_Avoid_: Campaign, blast, batch, mailing

**Dispatch log**:
Every Invitation Dispatch of every Household, Personal and Bulk, with its status history.
_Avoid_: send history, outbox, message log

**Invitation status**:
A Household's sending state worked out from its Dispatches: Not sent, Some sent, Queued, Sent, Delivered or Bounced. Some sent while only Guest Links have gone (not all still Queued) and someone is left to reach: an invited adult with a Contact of their own who hasn't been sent theirs, or a Contact with no owner that hasn't been written to. A Household Link sent does the whole Household; minors, adults with no Contact and bouncing addresses are nobody to reach, and one send by any Channel reaches a person. Nobody is sent a second Invitation unless someone chooses to send again. Bounced when its newest bounce or complaint stands: nothing sent since has got past one, and no other address the Household still has had its latest Dispatch get past one. So one Guest's bounce doesn't hide another's Invitation, while an earlier send with no address, or to an address since removed, never hides a bounce.
_Avoid_: delivery status (that's one Dispatch's), invite state

**Sending progress**:
An Admin's counts of Invitation status, overall and per Inviter (Proposer), within the reach of Manage Invitations.
_Avoid_: send report, sending dashboard

**Send Run**:
A sender's walk, one tap per message, through the Households in their reach not yet sent an Invitation or with someone still left to reach (or also those already sent, to resend). One is open per sender; it can be paused and picked up on another device.
_Avoid_: batch, campaign, queue

**Invitation Message**:
The one message every digital Invitation carries, in the Household's Preferred Language.
_Avoid_: template, invite text

**Hero Asset**:
The Ceremony Asset sent with every Invitation Message: the Shared-by-default asset of the Household's first invited Ceremony, in the message's language. A Household marked to get each Ceremony's card separately gets each invited Ceremony's instead.
_Avoid_: main image, banner

**Hand Delivery**:
A printed card carried to one Household: who is delivering it (by default its Proposer) and whether it is To deliver or Delivered. Printed cards themselves are only a stock count, since every card is identical.
_Avoid_: Physical Delivery

**Post/Courier Dispatch**:
A printed card sent by post or courier to a Household's postal address, with carrier, tracking number and status (Dispatched, Delivered or Returned).

**Card QR**:
The QR code printed identically on every card. It leads to a phone-number or email entry; a known Contact who confirms a One-Time Code gets the same access as their Household Link.

**Help Number**:
The name and phone number of the person a Guest calls when they can't get into their link or the Card QR; shown on the Card QR page, on "link not found" pages and in every Auto-Reply. One for the whole wedding, set by Manage Setup holders.
_Avoid_: helpline, support number, Coordinator's number

**One-Time Code**:
A 6-digit code sent to an email address, proving the person typing it in controls that address. Valid 10 minutes, usable once, dead after 5 wrong tries, and replaced when a new one is asked for. Used for staff sign-in and, later, Contacts on the Card QR.

**User**:
A staff person who can sign in: the Super Admin, an Admin, an Inviter or a Coordinator, stored with one Role and an active flag. Guests are never Users. Email addresses are unique whatever their capitals, and at most one User is the Super Admin.
_Avoid_: Account holder, member, login

**Session**:
One signed-in device of a User. Starts when they enter a One-Time Code, lasts exactly 30 days from sign-in (never extended by use), and ends sooner when they sign out or are deactivated. Only a hash of its token is stored, and the User is read from the database on every request.
_Avoid_: Login, token, cookie

**Docs Pass**:
The 15-minute signed cookie that lets a signed-in staff person read the docs site, for the manuals or for everything. It is renewed from the live Session, so signing out reaches the docs within 15 minutes.
_Avoid_: Docs login, docs token

**Vendor**:
A business the families hire: a caterer, event organizer, decorator, hotel or cab agency. Each Ceremony can have its own Vendors. An Expense is a Vendor's bill.

**Vendor sheet**:
The page (printed or CSV) one Vendor is given for one Ceremony: each of its Headcount Items' Finalized number with Diet, Food Need and plate counts. Counts only: no names, no Side split, no Health Notes. Staff share it themselves; the app never sends it.

**Headcount Item**:
One thing counted per person that a Vendor provides, for a Ceremony (meals by Diet and Food Need, seats, return gifts) or for a journey (cab or bus seats on a Required Leg or Transfer).

**Headcount**:
The number for one Headcount Item. The app **proposes** it, showing Confirmed (attending), Expected (Confirmed plus a likely share of the unanswered) and Maximum (all invited minus those who declined), split by diet and Side. Beside it an **AI suggestion** may give a second number from counts only (ADR-018). An Admin or the Super Admin revises it and **finalizes** it; only a Finalized Headcount is given to the Vendor, and later changes to it are logged. For meals the number is **plates**: an **adult plate** for each Adult and Teen, a **child plate** for each Child, none for an Infant. It is **moved since finalized** when Expected differs from it by more than 5% or 5 people.

**Timeline**:
The wedding's milestones counted back from **C**, the date of the first Ceremony: "C − 65" means 65 days before it. C is the earliest date among the Ceremonies that have one (a Ceremony still Date to be announced, or removed, never holds it back); there is no C until a confirmed Schedule Change dates a Ceremony. Shown as calendar dates once there is a C.

**RSVP Deadline**:
The date by which an Admin wants each Ceremony's answers, by default three weeks before the first Ceremony. Unanswered Households are chased through the Planning Digest, grouped by Inviter. After the deadline they are unanswered, past deadline, never treated as declined, and their link still works.

**Availability**:
What is on offer in each city: its Gateways, Hotels and Room Types, Travel Options, Vendors and Vehicle Types.

**Setup Panel**:
Where the Super Admin manages the wedding's setup: Ceremonies (Kind, date, city, venue), Places, Gateways, Hotels and Room Types, Travel Options, Vendors and Vehicle Types, with the Availability of each city at a glance. Anyone else needs the Manage Setup Permission, and even then can only propose a Schedule Change. Each area of the panel (Ceremonies, Places, Hotels…) is a **Setup section**, shown only to people holding the Permission it needs.

## Links & RSVP

**Magic Link**:
A secret, no-login link: a Household Link or a Guest Link. It belongs to exactly one Household (or one Guest in it) and never reveals anything about another Household. Its secret part comes after a `#` in the address, so it never reaches a server's logs; a revoked or replaced link simply stops working (ADR-024, ADR-030).

**Link Scope**:
What a Magic Link lets a request reach: one Household (a Household Link), or one Guest in it (a Guest Link). Every Guest-facing request is limited to its Link Scope, checked in one place.

**Household Link**:
The Magic Link for a whole Household, shared by its Contacts: where the Household RSVPs for everyone, adds people, and gives details, notes and uploads for any of its Guests.

**Guest Link**:
The Magic Link for one Guest, showing their Itinerary. Minors never get one; their Itinerary shows on the Household Link and their parents' Guest Links. Sent to the Guest's own number, or to the Household's Contacts if they have none. In a Bulk Run, an adult invited Guest's own email address gets it, in a personal Invitation Message. Opens on that Guest's own Itinerary, and can answer for the whole Household as the Household Link can, except that it reaches Health Notes and Consents only for its own Guest and the Household's children (ADR-022, 2026-12-20 and 2026-12-25).

**Itinerary**:
One Guest's own schedule: the Ceremonies they are invited to and every booking that covers them, with tickets and vouchers, even when shared with others. The source of truth for every Guest Notice, and downloadable as a calendar file.

**RSVP**:
A Household's answer on who attends which Ceremony, with each attending Guest's Travel Need, Stay Need, Transfer Needs and Stay Window. Never contains cost or payment information.

**Travel Leg**:
One journey the RSVP asks a Guest about, derived from their home city and the dated Ceremonies they attend in date order, split at Gateways; its Travel Need is answered per leg, and a Host-arranged one becomes a Required Leg once its Assistance Request is Approved.
_Avoid_: trip, journey segment

**Travel Need**:
Per Guest, **per Travel Leg**: Host-arranged, Self-arranged or Not needed. Distinct from not yet answered. The Guest marks in the RSVP which legs they want help with (typically Self-arranged to a Gateway, Host-arranged from it); a Host-arranged leg is an Assistance Request. Holders of Enter RSVPs (Admins and Inviters by default) or Request Assistance see them; staff can't change them yet.

**Stay Need**:
Per Guest: Host-arranged, Self-arranged or Not needed (e.g. staying at home or with relatives). Distinct from not yet answered. Host-arranged is an Assistance Request.

**Assistance Request**:
A Guest asking the families to arrange something: a Host-arranged leg, a Host-arranged stay, or a Needed transfer. It is Requested, Approved, Declined or **Withdrawn** (the Guest no longer asks: the answer changed, or they are no longer attending); only holders of Approve Travel & Stay decide. Only an Approved one creates Required Legs, Nights or Transfers. A Declined one asks the Guest to arrange it themselves and never changes their attendance: a Guest who answered attending stays attending.

**Transfer Need**:
Per attending Guest, whether they need a local ride within a city: to and from each Ceremony, and between their arrival or departure point and where they stay. Asked for each dated Ceremony they attend. Needed or Not needed, distinct from not yet answered. Each Needed one gives a Place (typed as text and a city until it is pinned) and a time (arrival or departure time, or when to be picked up).

**Stay Window**:
A Guest's arrival and departure dates, or "same day".

## Travel, Stay & Booking

**Place**:
A named location with a map pin and a city, such as a station, airport, hotel, Ceremony venue or a relative's home. Every Required Leg, Required Transfer and booking starts and ends at a Place. Chosen from map search wherever a good match exists; otherwise someone types the address and drops the pin by hand. A Place with no pin is **Unpinned** until an Admin pins it, and an Unpinned Place cannot be pooled. A pin from Google search is refreshed from Google every 25 days; a hand-dropped pin is the families' own. A Place is **shared** (offered for reuse; one per Google place ID, so the same station is one Place) or belongs to one Household (a relative's home typed on a link page: never offered to anyone else and erased with the Household). Duplicates are merged by the Super Admin or a Manage Setup holder; the merged Place is kept as *merged into* the other.
_Avoid_: Location, address, point

**Pin source**:
Where a Place's pin came from: **Google** (chosen from place search; refreshed from Google every 25 days and deleted at Archived) or **hand** (pasted from a Google Maps link or typed as latitude and longitude: the families' own, never overwritten). Moving a Google pin by hand makes it hand.
_Avoid_: geocode, location source

**Unpinned queue**:
The Admins' list of Places with no pin, each waiting to be pinned by search or a pasted link. An Unpinned Place cannot be pooled.
_Avoid_: pin backlog

**Required Night**:
One night a Guest must be lodged in a particular city, derived from their Stay Window and the Ceremonies they attend, once their Stay Need's Assistance Request is Approved.

**Gateway**:
A Place an Admin names as where host-arranged travel can begin for a Ceremony city, such as an airport or main station in a nearby big city. Long journeys are split there.

**Required Leg**:
One journey a Guest must make, derived from the cities of their Ceremonies in date order and split at a Gateway where one applies, once its Assistance Request is Approved, e.g. Home → Chennai airport, then Chennai airport → Puducherry, and back the same way.

**Required Transfer**:
One short ride a Guest must make within one city: arrival point → lodging, lodging ↔ Ceremony venue, or lodging → departure point. Arises from a Needed Transfer Need when its Assistance Request is Approved, or when a holder of Approve Travel & Stay marks the Ceremony **Transfers Provided**, which approves them all; otherwise it is listed as requested, not offered.

**Travel Group**:
One transport booking (a cab, a train or flight ticket) covering one or more Guests over one or more Required Legs or Required Transfers. A cab's Travel Group has a Vehicle Type and can never hold more Guests than its seats. It is **Planned** (drafted by Cab Pooling or an Admin, nothing booked yet) or **Booked** (an Admin confirmed it with a vendor). A Booked cab carries its **driver details** (name, mobile, vehicle number), entered by Admins or the Coordinators posted at its pickup or escorting it, and shown on its Guests' Itineraries.

**Hotel**:
A Place where the families book rooms, with its Room Types, and whether it requires *ID at check-in*. Lodging Allocations are made at a Hotel; a relative's home is a Place but not a Hotel.

**Room Type**:
A kind of room a Hotel offers: how many Guests it **sleeps** at its rate, its **Max Occupancy** with extra beds (equal to sleeps if the Hotel allows none), its usual price, its Room Blocks, and its **features** (e.g. ground floor or lift access, accessible bathroom, western toilet, AC). Features are what the families ask the Hotel for; a particular room is never chosen in advance.

**Travel Option**:
A way to make a journey between two Places that the families offer or recommend, e.g. Chennai airport → Puducherry by Tempo Traveller from a cab Vendor (about 3 hours), or a suggested train for Guests arranging their own travel. Each is either **Offered** (the families arrange and pay; Cab Pooling drafts only from these) or **Recommended** (advice for Guests arranging their own travel). The RSVP shows Guests both.

**Vehicle Type**:
A kind of cab the families hire, with its seats, usual price and whether it is step-free or wheelchair-ready, e.g. Sedan (4), SUV (6), Tempo Traveller (12). Set by an Admin.
_Avoid_: Trip, ride

**Room Block**:
Rooms of one Room Type a Hotel holds for the wedding on one night, with a **release date** (never after the night) after which unconfirmed ones go back to the Hotel. It is entered for a **run of nights** in one step (one rooms-held figure and one release date) but stored **per night**, one row per Room Type and night, and each night can then be edited alone. A room booked beyond the block is **outside the block**.
_Avoid_: Allotment, hold, inventory

**Lodging Allocation**:
One room of a Room Type for one or more Guests over a run of nights: a virtual allotment, not a particular room. **Planned** (drafted by Room Drafting or an Admin) or **Booked** (an Admin confirmed it with the Hotel). It never holds more Guests than its Room Type's Max Occupancy (Infants not counted). Its room number is known only at check-in and is recorded then. Holds Guests of one Household unless an Admin puts several together.
_Avoid_: Room booking

**Driver Sheet**:
The Personal-mode message a Coordinator or Admin sends to a cab's driver: each Guest's name, pickup Place and time, one phone number per Household, and Access Needs only as "step-free vehicle" or "needs help walking". Drivers get nothing else and never a link or login.

**Room Drafting**:
The app drafting Planned Lodging Allocations from Approved stays: each Household on its own, into Room Types whose features meet its Guests' Access Needs, in the fewest rooms and then the cheapest, filling each only up to its sleeps and never beyond the night's Room Block; Guests who don't fit are left **Unplaced** for an Admin. It may offer an extra bed for a Child or Teen as a cheaper option for an Admin to apply, never for an adult. Never mixes Households, never books, and re-drafts only Planned allocations no Admin has edited.

**Cab Pooling**:
The app drafting Planned Travel Groups by putting Guests with nearby pickups at similar times, heading the same way, into the fewest, cheapest-per-seat cabs. It re-drafts only Planned groups no Admin has edited, and never books anything.

**Unmet Need**:
A Required Night, Required Leg or Required Transfer that no Booked booking covers yet (a Planned cab shows as Planned, not Booked). A need is Booked only when all its Required Nights, Legs or Transfers are covered.

**Booking Gap Report**:
The Admin planner view showing every attending Guest's needs as Booked or Unmet, with Assistance Requests awaiting approval, Declined ones, Not needed, and unanswered listed separately.

**Planning Digest**:
A checklist of what still needs doing, sent on a schedule (default every 6 hours) to the Digest Recipients: accepted Households not yet sent an Invitation, Invitations with no RSVP, Assistance Requests awaiting approval, Declined ones not yet resolved by their Proposer, Unmet Needs (travel, rooms, transfers), Unpinned Places, Room Blocks nearing release with rooms not Booked, Room Blocks full, Planned rooms in a released block, Ops Conflicts, Unmatched replies, Coordinators not logged in and Posts with no Coordinator on the eve of a Ceremony, and overdue Wind-down steps. Done items drop off. Never contains costs.

**Digest Recipient**:
A person who receives the Planning Digest, by Email only. No Telegram bot: a Digest names Households and Guests, and Telegram's servers are outside India. A names-free Telegram nudge (counts and a link) may be added later.

## Costs

**Expense**:
One actual vendor bill (base, extras and tax), with its Expense Category and invoice, covering any number of Lodging Allocations and Travel Groups, or none (e.g. decor). Only holders of record Expenses create or confirm one.
_Avoid_: Cost, bill, package

**Expense Category**:
What an Expense is for: Catering, Accommodation, Transport, Decor, Venue, Printing or Other.

**Submitted Bill**:
A bill photo or PDF handed in by anyone with a staff login, with its Vendor and a note, without giving them cost access. Read by Bill Reading into a draft Expense that a holder of record Expenses confirms or rejects.

**Bill Reading**:
An AI model hosted in India reading a Submitted Bill into a draft Expense: Vendor, invoice number and date, GSTIN, amounts, line items, a suggested Expense Category and the bookings it likely covers. Never final until a person confirms it.

**Split Strategy**:
How one Expense is divided among the Guests it covers: Equal, Weighted (by nights or seats) or Manual. Guests are never billed; their shares roll up to Bearing Sides.

**Payer**:
Who actually paid an Expense, with how much: a Side, or an individual making an Advance. One Expense may have several Payers, adding up to its total. Answers "who is out of pocket?"

**Advance**:
Money a family member pays towards an Expense on their Side's behalf. Repaid outside the app and then marked **Repaid** with the date and how.

**Bearing Side**:
The Side that ultimately carries a cost, as agreed between the families rather than inferred from Guest Sides. **The Groom's Side by default, for every cost**, including Expenses that cover no Guests. Overridden per Household, Guest, Travel Group or Expense where agreed, e.g. some travel legs borne by the Bride's Side. Answers "whose cost was this?" Every change away from the default records who agreed, one person from each Side, with a note.

**Settlement**:
What one Side owes the other once every Expense's Payers are compared with its Bearing Sides: one net figure, with a statement of only the items that cross between Sides. Advances within a Side are not part of it. Settled outside the app and marked **Closed** by the Super Admin; any later change to an Expense reopens it.

## Operations

**Ops Event**:
A permanent, timestamped fact a Coordinator records, such as picked up, no-show, arrived or checked in (with the room number the Hotel gave). A Guest's on-the-ground status is derived from these and never overwritten.

**Installable Web App**:
The web app added to a phone's home screen from the browser, so it opens like an app and its Coordinator screens work without signal. The same app as in the browser, with every feature; a Capacitor Android build is deferred (ADR-003).
_Avoid_: PWA, native app, mobile app

**This phone**:
The screen at `/this-phone` where a staff person checks, where they have signal, that the app opens without signal, that the phone keeps the app's saved data, and whether the app runs from the home screen or from a browser. Reads only the browser, so it works offline; shows how to add the app to the home screen when it isn't there yet.
_Avoid_: Device check, readiness

**Update banner**:
The bar on every staff screen that appears when a new version of the app is waiting. The app reloads only when **Update** is tapped, never by itself; **Later** hides it until the next new version. Never shown on Guest screens, which take the new version the next time their link is opened.
_Avoid_: Notification, update prompt

**Offline Action Queue**:
Ops Events recorded without signal, held on the Coordinator's phone (in the browser's storage) until they reconnect.

**Ops Conflict**:
Ops Events that contradict each other for the same Guest and booking. Flagged for an Admin; never resolved automatically.

**Hot Period**:
A stretch of time an Admin marks as busy, such as a Bulk send evening or Ceremony days, during which the app is kept ready so the first visitor waits no longer than anyone else. Any other time is cold, when the first visit after a quiet spell can take a few seconds. Ceremony days are Hot Periods by default: each dated Ceremony has one (6:00 am to 11:59 pm, on) that follows its date and can be switched off or given other hours. Each Hot Period shows whether its **schedule is in place** (the app's warm pings are set up) or **not in place** (saved, but the scheduler didn't answer: press Retry). A Hot Period is *Upcoming*, *Active now*, *Ended*, or *Switched off*.

## Messages & Documents

**Guest Notice**:
A message owed to a Guest because something on their Itinerary changed: a booking Booked, changed or cancelled, a pickup time or Place changed, a cab's driver details added or changed, an Assistance Request Declined, an Assistance Request Approved that needs something from the Guest (Passenger Details or an ID Proof), or a Ceremony Update. Never raised for a Planned cab or a request still Requested. It points to the Guest's link rather than standing alone. Email Notices go out at most once a day per email address, or at once when the travel is within 48 hours; Ceremony Updates go out when their Schedule Change is confirmed.
_Avoid_: Notification, alert, update message

**Notice Run**:
A Send Run through Guest Notices: Personal mode, over the Guest Notices that email did not deliver (no email Contact, or a bounce). Done by Coordinators and Admins; an Inviter may run only Ceremony Updates for their Circle. Households with no digital Contact are listed to call or tell in person, and marked done by hand.

**Triage Inbox**:
The queue of **Replies**: free-text emails sent back to the wedding's addresses in answer to Invitations, Ceremony Updates and Guest Notices. Works only when the Sending Account is the Wedding domain (ADR-029). A Reply from a Contact of exactly one accepted Household is matched to it; otherwise it is **Unmatched** until an Admin attaches it. Read by holders of **Handle Replies**.

**Reply**:
One free-text email received at a wedding address, filed in the Triage Inbox as matched or Unmatched, and Unread, Read, Resolved or Not a reply. Staff record what it says on the Household, then mark it Resolved. _Avoid_: message, inbound, ticket.

**Handle Replies**:
The Permission to read and resolve Replies in the Triage Inbox (Admins and Coordinators by default). Opening a Reply's Household still needs that Household within your reach.

**Auto-Reply**:
The single automatic response, on the same Channel (email), to a free-text **Reply**, at most once per 24 hours per address, and 100 in 24 hours for the whole wedding (30 of them to senders who matched no Household). Contains the Household Link (and the **Help Number**) only when the sender matches exactly one Household; otherwise only the Help Number. With no Help Number set, a matched sender gets the link alone and anyone else gets nothing. Sent only to the stored Contact address or the From address; never to automatic senders, spam or DMARC failures, and only while the Sending Account is the Wedding domain.

**Consent**:
A Guest or Household agreeing, on their link and in their language (or relayed by staff, for a Health Note), to one specific use of their data before it is entered: the **Privacy Notice** (on first visit, before anything can be answered), an ID Proof upload, a Health Note, or a minor's details given by their guardian. Recorded with who, when, which wording version and the language shown; optional ones can be withdrawn (on the link, under **Your consents**), which runs the kind's deletion and keeps the record without the data. The Privacy Notice is accepted per link: the Household Link's acceptance is the Household's, each Guest Link needs that Guest's own.

**Guardian consent**:
The **Consent** an adult Guest of a Household gives, by name, on the Household Link or their own Guest Link, before any of a minor's optional details (age, Diet, Food and Access Needs, Health Note, ID Proof) can be entered there. One per minor per wording version. Withdrawing it erases those details and keeps the minor's name and attendance. _Avoid_: parental permission.

**Deletion Request**:
A Household's request, from its Household Link or relayed to the Super Admin by phone, the family mailbox or in person, to have all its details deleted. The Household may cancel it until it is acted on; only the Super Admin carries it out or closes it, and it erases nothing by itself. _Avoid_: erasure request, removal request.

**Consent wording**:
The exact text shown for one kind of Consent, with a version. A changed meaning is a new version and asks again; a corrected translation is not. _Avoid_: terms, T&C.

**ID Proof**:
A Guest's government ID (a masked Aadhaar by default), asked for **only when a booking needs it**: an Approved stay at a Hotel marked *ID required at check-in*, or a Host-arranged ticket an Admin marks *ID needed* (e.g. a Tatkal train ticket). Never asked for in the RSVP otherwise. Visible only to people allowed to see it, and destroyed when the Super Admin purges ID Proofs after the wedding.

**Passenger Details**:
What an Admin needs to book a Host-arranged train or flight for a Guest: name as on their ID, gender, birth date or age, and berth or seat preference. Asked only for Guests with an Approved leg by train or air; no ID number or copy unless that ticket is marked *ID needed*.

**Wind-down Stage**:
Where the app stands after the wedding, moved on only by the Super Admin, never automatically: **Live** (everything works), **Archived** (links show a thank-you page, nothing is sent, cost holders keep read-only access until the Settlement is closed) or **Closed** (final export taken, all data deleted).

**Import Batch**:
One spreadsheet (CSV or Excel) of Households loaded at once. The uploader says which column means what, reads a **preview** (every Household as Create, Update, Skip or Error, with old → new for each change) and only then presses Apply, which writes all of it or nothing. The file is never stored, nor any column the uploader left out; the mapped values and the preview are deleted when the batch is applied, cancelled or 24 hours old (statuses: uploaded, previewed, applied, cancelled, expired). Uploading an updated sheet again matches each Household by its name and a shared Contact, so reloading never duplicates anyone and never deletes anyone; a preview the guest list has outgrown is refused and made again. Every Household, Guest and Contact it writes records which Import Batch it came from. Every Household names the proposer whose Invitation Quota it counts against; Quotas are counted in sheet order and a Household that would exceed one is an Error. A status column sets each Household to Proposed (the default when blank) or Accepted, which works only if the uploader may accept for that proposer. One that shares a phone or email with another proposer's Proposed Household merges into it; an Accepted Household is never set back to Proposed.

## Build & Deploy

**Environment**:
Where a copy of the app runs: **dev** (a cloud session's own Postgres, seed data only), **staging** (seed data only) or **production** (all real data). Set by `APP_ENV`.
_Avoid_: Stage, tier, instance

**Environment Marker**:
A one-row table in each database naming the Environment it belongs to, written when the database is first migrated and never changed. The ops entrypoint checks it before seeding or resetting, so a staging command can't wipe a production database.
_Avoid_: Env flag, database label

**Seed Wedding**:
The invented wedding that `seed` and `reset-and-seed` write in dev and staging: staff in every Role plus the Seed Cast. Identical every time (same names, ids and emails). Never real people; dev emails end `@seed.invalid`, staging emails are `+tag` addresses of the family mailbox. Never in production.
_Avoid_: Demo data, fixtures, test data

**Seed Cast**:
The invented Households and Guests of the Seed Wedding (families, Sides, cities, a Preferred Language mix), in two sizes: standard (50 Households, the dev default) and large (400, a staging setting). It includes one **Known Seed Guest** (and the roster one **Known Seed Staff** person) with fixed, obviously invented details that tests look for, such as the log-scrubbing test. Data only until Epic 2 adds the tables.
_Avoid_: Dummy guests, sample users

**Provider**:
An external service behind a small provider-neutral interface (object storage, email sender; later Bedrock, Google place search, Google Translation), chosen per kind by configuration: a **fake** in dev, the real one (e.g. S3, SES) in staging and production. Domain code never imports its SDK.
_Avoid_: Vendor (that's a hotel, driver or caterer), integration, plugin

**Email Stream**:
One of the four named purposes an email is sent for: `invites`, `rsvp`, `codes`, `updates`. Each sends from its own address (`invites@…`) when the Sending Account is the wedding domain, so replies and reputation stay apart; a Gmail account sends all four from its one address.
_Avoid_: Mailing list, channel (Email itself is the Channel)

**Sending Account**:
Where the app's email goes out from, chosen by the Super Admin and switchable at any time: the **Wedding domain** (Amazon SES Mumbai, one address per Email Stream, delivery and bounce status, replies into the Triage Inbox) or a **Gmail account** (the Gmail API with a send-only grant, all Streams from one address, a daily budget with the rest queued for the next day, no delivery status, replies read in Gmail). ADR-029.
_Avoid_: Mail server, from-address, mailbox

**Grant refused**:
The state of the Gmail connection once Google answers `invalid_grant`: the app can no longer send from that Gmail account (it was removed in Google's settings, the password changed, or the grant expired). Settings → Email says so, the Gmail account can't be chosen, its emails wait in the Email Queue, a One-Time Code goes from the Wedding domain instead, and the failed-send event is raised at most once an hour. **Reconnect Gmail** clears it. _Avoid_: Token expired, Gmail down

**Email Queue**:
Where every email except a One-Time Code waits until the worker hands it over, oldest first. A queued row holds a message reference (kind and id), never a rendered body or a Magic Link token; the kind's renderer builds the message when it goes. On the Wedding domain it empties at SES's per-second rate; on a Gmail account it empties within the Daily Budget. A refused Gmail grant holds it and nothing is lost. The queue summary (counts only) is for Bulk Send, Manage Settings and Manage Hot Periods holders.
_Avoid_: Outbox (that is the Dev Outbox), mail queue, send list

**Daily Budget**:
The most recipients the app emails through a Gmail account in any rolling 24 hours: a Super Admin setting from 1 to 2000, default 400, in the settings history. One-Time Codes always go at once and count against it; everything else waits in the Email Queue when it is used up. The Wedding domain has none.
_Avoid_: Quota (that is an Inviter's Invitation Quota), limit, daily cap

**Email record**:
The row kept for every email the app sends, whatever its Email Stream: stream, priority (`code` or `normal`), recipient, the Sending Account that sent it, provider and provider message id, status (**Handed over** or **Failed** for now), error code and times. It never holds the body or a Magic Link token. Written by the Sending Account's `submit`, the only way the app sends email.
_Avoid_: Mail log, sent folder

**Dev Outbox**:
Where the fake email senders keep every message they would have sent, readable by tests and on the dev-only page `/api/dev/outbox`. It shows which Sending Account sent each one: `fake` stands in for the Wedding domain and `fake-gmail` for a Gmail account. Exists only in dev.
_Avoid_: Mail log, sent folder

**Release**:
The commit SHA a running API, ops function and web bundle were built from; reported by the health endpoint. Each deploy ships one Release, and its image and web bundle are tagged with that SHA. Rolling back means deploying an earlier Release from `main`: it reuses that Release's production image if it still exists and skips migrations, never downgrading the database.
_Avoid_: Version, build number, rollback deploy

**Request ID**:
The id (a UUID) one request carries from the browser through the API into any job it starts, written in every log line so one failure can be followed across components; returned on every API response as `X-Request-ID`. Its first 8 characters are the reference shown on the "Something went wrong" screen.
_Avoid_: Trace id, correlation id, error code

**Error Alarm**:
A CloudWatch alarm on API errors, Lambda errors or throttles, failed email sends or a burst of client errors, emailed through the Environment's one alerts topic, to the builder and the Tech Deputies (the `ALERT_EMAILS` list, the same for staging and production). Each email names the saved Logs Insights query to open.
_Avoid_: alert, error alert

**Client Error Report**:
What the web app sends to `POST /api/client-errors` when a screen breaks (an uncaught error, an unhandled rejection) or the browser blocks something under the Content Security Policy: the kind, the screen's name and path, the Release, the last Request ID, the error's type and message, browser and OS, and its stack; never form values, page text, the query string or the `#` fragment. The API scrubs the message with the logging module's pattern net (ADR-021, amended 2026-12-20). Logged as one `client error` line with component `web`; a breaking error also shows "Something went wrong" with the reference.
_Avoid_: Crash report, bug report, telemetry, Sentry event

**Content Security Policy**:
The browser rule, written once in `security/headers.json` and served by CloudFront and by the web app's dev and preview servers, that the app and the docs site load scripts, styles, fonts and data only from their own origin (no inline script, no third-party script). A screen that needs more gets a named, ADR-referenced widening, never a quiet edit; a violation fails a Playwright test and, on a phone, is reported as a Client Error Report of kind `csp_violation`.
_Avoid_: CSP file, security headers file

**Forced Deploy**:
A production deploy that goes ahead even though required checks failed or are missing, because the builder said "force prod" (or "bypass checks") or the builder or a Tech Deputy set **force** themselves. The checks still run; the run is marked FORCED with the failed checks listed, the Tech Deputies are notified and a `forced-deploy` issue stays open until every required check passes on `main` again. It never overrides the Change Freeze or the rule that production deploys only from `main`.
_Avoid_: Hotfix, override, skip checks, emergency deploy

**Accepted Finding**:
A high or critical vulnerability that the dependency or image scan reports and that has no fix yet, written into the one reviewed file `security/accepted-findings.yaml` with its id, package, reason, who accepted it and an expiry date at most 30 days ahead, so the scan passes meanwhile. After its expiry day it suppresses nothing and fails the scan until it is fixed, removed or renewed with a new review. A secret is never an Accepted Finding: it is rotated (ADR-020, ADR-024; Spec 0.2).
_Avoid_: Ignored vulnerability, waiver, exception, suppression

**Change Freeze**:
From 7 days before the first Ceremony (the date the Super Admin sets in `CHANGE_FREEZE_FROM`), production takes only changes the previous Release's database can run with: any pending contract migration stops the deploy, even a Forced Deploy. Expand migrations and rollbacks still go. Staging is not frozen.
_Avoid_: Code freeze, lockdown, deploy freeze

**Production deploy log**:
The one pinned GitHub issue that every Deploy production run comments on, go, stop or failed: who asked, why, the commit, what changed since the previous Release and the result, mentioning the Tech Deputies. Its number is the `DEPLOY_LOG_ISSUE` repository variable (ADR-017, ADR-020).
_Avoid_: Deploy history, release notes, audit issue

**Restore Drill**:
A rehearsal in which the builder or a Tech Deputy restores a real production backup into a throw-away PostgreSQL inside AWS CloudShell in Mumbai, reads the counts-only report and lets the drill delete everything (`ops/db-backup/drill.sh`). Never into staging, never outside India; each person posts the report on the drill ticket before C − 65 (ADR-013, ADR-017).
_Avoid_: Test restore, DR test, backup test

**Tech Deputy**:
One of at least two trusted people besides the builder, one from each Side, who can run the runbook: deploy or roll back production, restore a backup, fix email sending. Every production deploy mentions them; they hold their own logins and are never named in the repo (their GitHub handles are the `TECH_DEPUTIES` repository variable) (ADR-017).
_Avoid_: Backup admin, deputy admin, on-call, ops person
