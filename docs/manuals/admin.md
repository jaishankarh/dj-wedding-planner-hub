# Admin manual

## Signing in and out

**What it's for:** getting into the app on your phone. There is no password.

**Who can do it:** anyone with an active account (Admins).

**Steps**

1. Open the app and type your email. Capitals and stray spaces don't matter.
2. Tap **Send code**. A 6-digit code arrives from `codes@` and works once, for 10 minutes. The email has no link; just type the digits (your phone may offer them above the keypad).
3. Type the code and tap **Sign in**. You stay signed in on this device for 30 days, then ask for a new code.
4. To leave a device clean (a shared phone, say), tap **Sign out** on the home screen.

If you open a page while signed out, you are sent to sign in and then back to that page.

**If something goes wrong**

- *"That code isn't right"*: check the digits. After 5 wrong tries the code stops working; tap **Send a new code**.
- *"That code has expired"*, *"already used"* or *"a newer code was sent"*: tap **Send a new code** and use the latest email only.
- *"Too many requests"*: wait an hour, then try again.
- *No email arrives*: check spam, check you typed the address the families have for you, and tell the Super Admin. For safety the app gives the same answer for every address, so it can't say whether yours is known.
- *You were deactivated*: you are signed out on your next tap. Ask the Super Admin.

## Your devices

**What it's for:** seeing where you're signed in, and signing out of a phone you've lost or no longer trust.

**Who can do it:** anyone with an active account (Admins), for their own devices.

**Steps**

1. Open the home screen. **My devices** lists each device as a plain label (for example "Chrome on Android"), when you signed in and when it was last used. The one in your hand says **This device**.
2. If you see one you don't recognise, or you lost a phone, tap **Sign out other devices**. Every other device is signed out on its very next tap; this one stays signed in. Tap **Sign out** to sign out of this device too.
3. To get back in on a new device, sign in with a new code as usual.

"Last used" is rounded to about 15 minutes.

**If something goes wrong**

- *You can't open the app on any device, or no device is in your hand*: ask the Super Admin or a Tech Deputy to sign you out of everywhere (a command they run); then sign in again with a new code.
- *The list shows a device you don't know even after signing out others*: someone else may have your email. Tell the Super Admin.

## Installing the app

**What it's for:** putting the app on your phone's home screen, so it opens like an app, full screen, with the wedding's name and icon, and opens even with no signal.

**Who can do it:** anyone (Admins). Nothing to download from an app store; it is the same app you use in the browser, with every screen.

**Steps on Android (Chrome)**

1. Open the app's address in Chrome and sign in.
2. Tap the browser menu (⋮), then **Install app** (or **Add to Home screen**), then **Install**.
3. Open the app from the new **DJ Wedding** icon from now on.

**Steps on iPhone or iPad (Safari)**

1. Open the app's address in **Safari** (not another browser) and sign in.
2. Tap **Share** (the square with an arrow), then **Add to Home Screen**, then **Add**.
3. Open the app from the new **DJ Wedding** icon from now on. On iPhone this matters: an app opened from the home screen keeps what it saves; a Safari tab may lose it after a few days unused.

**Check it: This phone**

On the home screen of the app, tap **This phone**. It shows:

- **Opens without signal**: **Yes** once the app has saved itself to the phone (keep it open for a minute where there is signal the first time). **Not yet** means wait and check again.
- **Keeps the app's saved data**: **Yes** when the browser agreed to keep the app's storage. **No** shows a red warning: add the app to your home screen and open it from there.
- **Opened from**: **Home screen** or **Browser**. In a browser on a phone it also tells you how to install, as above.

**Updates**

When a new version of the app is out, a dark bar says **A new version of the app is ready.** Tap **Update** when you're free; the app reloads once. Tap **Later** to keep working; the app never reloads by itself in the middle of something.

**If something goes wrong**

- *No Install or Add to Home Screen option*: on iPhone use Safari, not Chrome or another browser. On Android update Chrome. A private or incognito tab can't install apps.
- *This phone says Opens without signal: Not yet*: open the app where there is signal and keep it open for a minute, then check again. If it stays Not yet, tell the Super Admin or a Tech Deputy.
- *The app doesn't open with no signal*: open it once with signal after installing (or after an update) so it can save itself, then try again.
- *Keeps the app's saved data: No*: install the app to the home screen and open it from there; on Android, Chrome usually agrees once the app is installed.

## Reading the manuals

**What it's for:** reading these manuals on the docs site.

**Who can do it:** any signed-in Admin.

**Steps**

1. Open the docs link you were given. If you aren't signed in to the app, you are taken to sign in (email, then the 6-digit code) and then straight back to the page you wanted. You never sign in a second time.
2. You land on the manuals. You can read the manuals only.
3. The docs remember you for 15 minutes at a time and renew themselves quietly while you are signed in.

**If something goes wrong**

- *You keep going round to the sign-in page*: tap **Sign out** on the app's home screen, sign in again and open the docs link once more. If it still loops, tell the Super Admin: the fault is on the server side.
- *"This part of the docs isn't open to you"*: you tried a page outside the manuals. Ask the Super Admin for **View Developer Docs** if you need the developer docs.
- *A "TEST" banner at the top*: you are on the practice (staging) docs, which hold no real data. Use the real docs link you were given for the wedding.
- *You were signed out of the app but the docs still open*: that is expected for up to 15 minutes; after that the docs ask you to sign in again.

## Practising on staging

**What it's for:** trying the app on invented data. Staging never holds real people.

**Who can do it:** anyone the Super Admin gives a staging sign-in. The invented Admins are Arvind Seedwell and Lakshmi Testrao.

**Steps**

1. Open the staging site (every page says TEST) and sign in with a `+tag` email of the family mailbox, for example `family+admin-1@...`. The code arrives in the family mailbox.
2. Everything you do is wiped at the next reset.

**If something goes wrong**

- *No code arrives*: check the family mailbox and spam, and ask the Super Admin.
- *The page says TEST*: that is staging, and it is meant to. Real people and the real wedding are on the site without that bar.
- *The code's subject starts with [TEST]*: staging marks every email that way, and it only ever mails the family mailbox, so nobody real is emailed.

## My access (what you can do in the app)

**What it's for:** to see your Role and every Permission you hold, in plain English, and where each one came from: **Your Role** (it comes with the Role), **Given to you** (the Super Admin or an Admin granted it) or **From a request** (it came from an approved request). The app hides screens and buttons you can't use; the server still refuses anything you try anyway.

**Who can do it:** every signed-in person, an Admin. It only ever shows your own access.

**Steps**

1. Sign in and tap **My access** on the home screen.
2. Read the list under **What you can do**. A Permission for chosen hotels shows which ones.

**If something goes wrong**

- *A screen says "You don't have permission to do this"*: you opened a link (a bookmark, an old message) to something your access doesn't include. Tap **See what you can do**, and ask the Super Admin if you think you should have it.
- *A Permission you were given isn't listed*: it was withdrawn, or your Role changed. The list is read fresh every time you open it.


## Asking for Enter RSVPs

**What it's for:** Enter RSVPs lets you record who is coming, ages, children's details and Health Notes on a Household's behalf, for example for an elderly relative on the phone, and see its travel, stay and ride answers. You can't enter or change travel, stay or rides: ask the family to fill those in on their Household Link. You have it from the start. If the Super Admin has taken it away from the Admin Role, you can ask for it with a short reason.

**Who can do it:** an Admin, unless the Super Admin has changed who may ask. If you don't see the section below on My access, you can't ask.

**Steps**

1. Tap **My access** on the home screen and find **Enter RSVPs**.
2. Type why you need it, in a line, and tap **Ask for Enter RSVPs**. The status shows **Requested**.
3. Come back to My access later. **Approved** means you hold it now (it also appears under **What you can do**, marked *From a request*). **Declined** shows the Super Admin's note if they left one, and you may ask again.

**If something goes wrong**

- *"You already have a request waiting"*: one at a time; wait for the Super Admin.
- *"You can already enter RSVPs"*: you hold it already, from your Role or an earlier approval.
- *There is no Enter RSVPs section*: you're not on the list of people who may ask. Ask the Super Admin.
- *It was approved and later disappeared*: the Super Admin took it away. You may ask again, or ask them why.

## When a Household asks you to delete its details

**What it's for:** so a family's request reaches the one person who can act on it, the Super Admin.

**Who can do it:** anyone can pass it on. Only the Super Admin can record, close or carry out a request.

**Steps**

1. If they have their **Household Link**, ask them to open it and tap **Delete our details** at the bottom ([Guest manual](guest.md#asking-to-delete-your-details)). The Super Admin is emailed at once.
2. Otherwise tell the Super Admin the same day, by phone or in person, which Household asked and when. The Super Admin logs it.
3. Don't remove or edit the Household yourself as a way of doing it: **Remove Household** hides it and deletes nothing.

**If they change their mind:** they tap **Cancel request** on their link, or you tell the Super Admin.

## Staff directory and View ID Proofs

**What it's for:** to see who is on the team and who reports to whom, to see who may view ID Proofs (and for which hotels), and to give or take away that one ability. ID Proofs are only shown when a booking needs one, so give it to as few people as the work needs.

**Who can do it:** you, an Admin, and the Super Admin. Giving it is the only Permission you may give; you can't give it to yourself. You can revoke any View ID Proofs grant, including one the Super Admin made. Inviters and Coordinators can't.

**Steps**

1. On the home screen tap **ID Proofs access**.
2. **Who can see ID Proofs** lists each holder with their hotels, the note and who gave it. The Super Admin always can and isn't listed.
3. To give it: under **Give View ID Proofs** choose the person, choose **All hotels** or **Chosen hotels** (then type the hotel identifiers, separated by commas), add a note if you like, tap **Give access**. It applies on their next tap.
4. To take it away: tap **Revoke** under their name, then **Confirm revoke**. The record stays in the Super Admin's history.
5. **Staff directory** lists everyone active with their Role and, for an Inviter, their reporting Admin.

**If something goes wrong**

- *"They already hold View ID Proofs"*: nothing to do. To change the hotels, revoke and give it again.
- *You can't pick yourself or the Super Admin*: you may not give it to yourself, and the Super Admin holds it already.
- *"You don't have permission to do this"*: your access changed or the link is old. Tap **See what you can do**.

## The Acceptance Queue

**What it's for:** to decide which Households are put forward. The queue lists, oldest first, the **Proposed Households** of the Inviters who report to you, and your own. Accepting turns one into a Household with a **Proposer**; rejecting stops it counting for anyone and tells the proposers.

**Who can do it:** an Admin, with **Accept Households**. You can't accept for an Inviter who reports to another Admin. If someone else's Inviter's proposal ever shows here (the Super Admin moved them to you), it is yours to decide from that moment.

**Steps**
1. On Home, tap **Acceptance Queue**, then a proposal.
2. Read the proposers' notes, the phone numbers and Guests, and any **earlier Rejection** of the same family (matched by phone or email).
3. Tap **Accept**. If several people proposed it, first choose **Accept under** whom: the Proposer is the person who will follow up with the family. Or tap **Reject**, type an optional note the proposers read, and tap **Confirm Reject**.

An accepted Household appears at once in Households and in its Proposer's Circle. Nothing is emailed to the proposers: they see the result in **My proposals**.

**If it goes wrong:** "This proposal has already been decided or withdrawn" means the proposer withdrew it or someone else decided it first. A proposal that isn't there is one you may not decide (another Admin's Inviter) or that doesn't exist.

### Merged proposals, splitting and joining

**What it's for:** two people often propose the same family. A proposal whose phone number or email address equals a Contact of a live Proposed Household is merged into it (the oldest, if several match; those are marked "This matched several Proposed Households"). Names and postal addresses never merge.

**Who can do it:** the holder of **Accept Households** for the proposers concerned (the Super Admin, with Accept for Anyone, for anyone). A merged proposal whose proposers report to different Admins is in each Admin's queue; each can accept it only under one of their own proposers.

**Steps**
- Open the proposal: it lists every proposer with their note, and each Contact and Guest shows who added it. Under **Accept under**, pick one of *your* proposers.
- **Split**: if it is really two families sharing a Contact (a son handling his parents' family and his own), tick the proposer(s) to move under **Split this proposal** and tap **Split**. They go, with the Contacts and Guests they added, to a new Proposed Household in the queue; a Contact both typed stays with both. You can only move proposers you may accept for, and at least one proposer stays.
- **Join**: a proposal sharing a phone or email with an **accepted** Household is never merged. It is marked "Shares a Contact with an accepted Household" and names it. Tap **Join to …** to record the proposer on that Household (they see only "Accepted" in My proposals; nothing counts against their Quota), or simply **Accept** it as a separate Household. If another Admin's proposer is also on it, you can't join: split first ("split_first").

Merge, split and join are in the proposal's history. **If it goes wrong:** "not_a_proposer" means a proposer you may not accept for was chosen; a missing proposal is one outside your queue.

### Quota usage

**What it's for:** to see who is near their limit. **Quota usage** lists you and the Inviters who report to you now, each with their Invitation **Quota**, how many Households are **Proposed** and how many **Accepted** under them (Households, not people).

**Who can do it:** an Admin, with **Accept Households**. You see only your own proposers; the Super Admin sees everyone.

**Steps:** on Home, tap **Quota usage**.

**If it goes wrong:** accepting a proposal for someone whose Quota has since been lowered below what they've used is refused (*"This would take the proposer over their Invitation Quota"*): ask the Super Admin to raise it, or reject the proposal. An Inviter who moved to another Admin disappears from your list on the next load.

## Households

**What it's for:** to keep the wedding's list of Households (a family or group invited together) and the Guests in each, so that everything later (Invitations, RSVPs, travel, caterers' counts) works from one list, with the **Contacts** (phone numbers, emails, postal addresses) that reach each one. Each Guest also has a Diet, Food and Access Needs and a Staff Note.

**Who can do it:** you, an Admin, and the Super Admin, with **Manage Households**. Inviters and Coordinators don't see these screens.

**Steps**

1. On the home screen tap **Households**. The list shows each Household with its number of Guests, how many are on each Side, its home city, Preferred Channel and Language.
2. To find one, type part of the Household's name, any Guest's name, a phone number (typed any way, or just its last few digits, e.g. `4321`) or an email address (any capitals) in **Search Households**. **Side** shows Households with anyone on that Side; **Language** filters by Preferred Language. Tick **Only those that can't be reached** to list the Households marked **Can't be reached** (see the Preferred Channel warning below). **Show more** loads the next 50.
3. To add one, tap **Add a Household**: give it a name (e.g. "Rao family, Mysuru"), its **Default Side**, **Preferred Language** (English unless they read Kannada, Tamil or Hindi better), **Preferred Channel** if you know it, **Home city**, and, if you have it, the **Home location** (step 8). Type the Guests' names, one per line. Tap **Save Household**; the Household opens.
4. Every Guest starts on the Household's default Side. To change one (a Bride's Side cousin married into a Groom's Side family), tap **Edit** under the Guest, choose the **Side**, and **Save**.
5. To add a Guest later, fill in **Add a Guest** at the bottom of the Household: name and Side, then **Add Guest**.
6. To correct the Household, tap **Edit Household**, change what's wrong, and say **How were these details given?** (typed in by you, by phone, in person, or from the family's list). Changing the default Side affects only Guests added afterwards.

7. To remove a Household added by mistake, tap **Remove Household** at the bottom, then **Yes, remove …**. It disappears from the list and can no longer be changed; its history is kept, and any stay, travel or ride requests its Guests made are withdrawn. There is no undo in the app: ask the Super Admin if it was the wrong one.
8. **Home location** (optional) pins where the Household lives, for travel and cab pickups later. In Google Maps, find the home and drop a pin on it (press and hold), then copy the long link from the browser's address bar (it starts `https://www.google.com/maps/…`) or the coordinates Maps shows (e.g. `12.9716, 77.5946`), and paste it into **Home location** when adding the Household or under **Edit Household**. The app reads the pin from what you paste; it never opens the link or asks Google anything. The Household then shows **Open in Maps ↗** under Home location, which opens that spot in Maps. To remove it, empty the field under **Edit Household** and save. Like an address, a Home location is seen only by people with Manage Households and is never written to the app's logs.

Every change is kept in the Household's **Household history**: who changed what, from what to what, how and when. Tap **Household history** at the bottom of a Household to read it, newest first ("From the family's list" by "Seed data" marks entries made before anyone signed in).

### Copying, revoking and reissuing a link

The first time a family (or an adult with a Guest Link) opens a link, they see the **Privacy Notice** and tap **I agree** before the invitation shows. Tell them to expect it. It comes back only when the notice itself changes.

**What it's for:** every family has a **Household Link** to its own page of the wedding site, and each adult Guest can have a **Guest Link**. Here you get a link to send yourself, make a new one when a family has lost theirs or it went to the wrong person, or stop one.

**Who can do it:** you, an Admin, and the Super Admin, with **Manage Households**, for the Households you can see. Inviters and Coordinators can't.

**Steps**

1. Open the Household and find **Links**. There is a row for the **Household Link** and one for each Guest, saying whether a link is **Live**, when it was issued and by whom, or **No live link**. Children have no link of their own: they are reached through the Household Link.
2. Where there is no live link, tap **Get link**.
3. The link appears once. Tap **Copy** and paste it into your message to the family. **It won't be shown again**: the app keeps only a scrambled form of it, so copy it before you leave the screen.
4. To get the link again, or replace one that went astray, tap **New link**, read the warning and tap **Yes, make a new link**. The link in every message already sent **stops working at once**, so send the new one to everyone who needs it.
5. To stop a link without a new one, tap **Stop this link**, then **Yes, stop this link**. Anyone opening it sees **This link doesn't work** straight away.

Stopping or replacing a Household Link leaves Guest Links as they are, and the other way round. If you find a link went to the wrong person, deal with each live row they may have had. Entering an age or birth date that makes a Guest a child stops their link by itself, as does removing the Guest or the Household. Each change is in the **Household history**.

**If something goes wrong**

- *"There's already a live link"*: someone else got one a moment ago. Tap **New link** if you need it.
- *A child's row says it is live*: the first Ceremony's date or the age bands changed after the link was made. Tap **Stop this link**.
- *The family says their link doesn't work*: make a new one and send it to them.

### Who sees which Households

**What it's for:** each family's details are seen only by the staff who need them. Every Household is **accepted under** one person, its **Proposer** (shown on each row of **Households** and on the Household), who follows up with that family.

**Who sees what:**

- You (an Admin) and the Super Admin see **every accepted Household**, through the Permission **Reach every Household** that every Admin has.
- An Inviter sees only their **Circle**: the Households accepted under them (and, later, their own family and any an Admin adds for them).
- A Household that is only **proposed** (not accepted yet), or was rejected or withdrawn, is in nobody's list, search or Household screen; it appears only in the proposal screens.
- A Household you add yourself with **Add a Household** is accepted under you straight away: you are its Proposer.

**If it goes wrong:** if someone says a Household they should see "isn't found", it isn't accepted under them and isn't in their Circle: ask the Super Admin (or, once Circles arrive, add it to their Circle). "Not found" is the same answer the app gives for a Household that doesn't exist, on purpose, so nobody can guess at other families.

### Guest details: Diet, Food Needs, Access Needs and Staff Notes

**What it's for:** so that caterers' counts, rooms, cabs and pickups can later plan for each Guest: what they eat, any food needs, any help getting about, and a short practical note for the team.

**Who can do it:** anyone with **Manage Households**. Only people with Manage Households ever see a Staff Note.

**Steps**

1. Open the Household. Under each Guest you see their **Diet** (or **Diet not answered**), any Food and Access Needs, their **Staff Note**, and **Last entered by <name> · <how> · <date>**: who last entered the details, how they were given, and when.
2. Tap **Edit** under the Guest.
3. **Diet**: Veg, Non-veg or Jain. Leave it **Not answered** if the family hasn't said: "not answered" is never counted as Veg.
4. **Food Needs**: tick any of No sugar, Low salt, Satvik, Vegan. **Access Needs**: tick any of Wheelchair, Can't manage stairs, Needs help walking. Untick to clear.
5. **Staff Note** (at most 200 characters): practical arrangements only, e.g. "travels with a helper" or "prefers lower berth". **Never write a diagnosis or medical condition here**: those belong in a Health Note, with its own consent and tighter access (see [Health Notes](#health-notes)).
6. Say **How was this given?** (typed in by you, by phone, in person, or from the family's list) and tap **Save**. The Guest's "Last entered by" line and the Household history now show you, how and when.
7. You can also fill these in when adding a Guest, in **Add a Guest**.

### Removing a Guest

**What it's for:** to take out a Guest added by mistake (a duplicate, a wrong name) so they no longer count towards anything.

**Who can do it:** anyone with **Manage Households**.

**Steps**

1. Tap **Edit** under the Guest, then **Remove Guest**, then **Yes, remove <name>**. Any stay, travel or ride requests made for that Guest are withdrawn.
2. The Guest disappears from the Household, its Guest count and searches. The Household history keeps the record (**Guest removed**).
3. A phone or email that was that Guest's own becomes **The Household's**; nothing else changes.

There is no undo in the app. If you removed the wrong Guest, add them again (and tell the Super Admin if it matters).

**If something goes wrong (Guest details)**

- *"Staff Note is too long"*: keep it to 200 characters; nothing was saved.
- *"That Household isn't there any more"* when saving or removing a Guest: the Guest (or the Household) was already removed by someone else. Reload the Household.
- *You wrote something medical in a Staff Note by mistake*: edit the Guest, clear the note and **Save**. The old text stays in the Household history, which only people with Manage Households can read; tell the Super Admin.

### Ages and Age Groups

**What it's for:** so that caterers' plates, rooms and seats later know who is an adult, a teenager, a child or an infant. You never type an Age Group: the app works it out from the Guest's **birth date** or **age in years**, and shows it beside every Guest (**Adult**, **Teen**, **Child** or **Infant**).

**Who can do it:** you can *see* ages and Age Groups with **Manage Households**. *Entering or changing* a birth date or an age needs **Enter RSVPs** as well, because an age is something the family tells us (or someone the family trusts enters for them), and ages of minors are personal. Without Enter RSVPs the **Birth date** and **or Age in years** fields are shown greyed out, and a minor's **Diet**, **Food Needs** and **Access Needs** are greyed out too (a minor's name, Side and Staff Note you can still change). Ask the Super Admin for Enter RSVPs, with a short reason, if you need it.

**Steps**

1. Open the Household and tap **Edit** under the Guest (or fill in **Add a Guest**).
2. Type the **Birth date**, *or* the **Age in years** (0 to 120), whichever the family gives. Not both: typing one clears the other. Clear both to say "not known".
3. Say **How was this given?** and **Save**. The Guest's "Last entered by" line and the Household history record who entered it, how and when.
4. The Age Group appears beside the Guest at once. A Guest with no birth date and no age counts as an **Adult**, so plates and seats err on the safe side.

**How the Age Group is worked out:** as of the first Ceremony's date (today while no Ceremony has a date yet, so it can change when the Super Admin sets the dates in Setup), using the Super Admin's age bands (by default Infant under 5, Child 5–12, Teen 13–17, Adult 18 and over). A stated age is taken to be the Guest's age on that date. If the Super Admin changes the bands, every Age Group changes at once; you re-type nothing.

**A minor can't have their own phone number or email.** If you try to say a Contact is a minor's own ("Whose is it?"), or enter an age that makes a Guest who owns a Contact a minor, the app refuses with "…would make a Guest with their own phone number or email a minor". Open **Correct** on the Contact, set **Whose is it?** to **The Household's**, then enter the age.

**If something goes wrong (ages)**

- *"You need Enter RSVPs to enter ages or change a minor's details"*: you don't hold Enter RSVPs. Ask the Super Admin.
- *"Birth date can't be in the future"* or *"can't be more than 120 years ago"*, *"Age must be a whole number of years from 0 to 120"*, *"can't be given with a birth date"*: fix the field; nothing was saved.
- *The Age Group looks wrong*: check the age or birth date, then the bands in Settings (Super Admin). An age is as of the first Ceremony, not as of the day the family told you.

### The Household Size Cap

**What it's for:** one Household can hold only so many Guests (at first 8), so the numbers Households plan with stay true. The cap counts **everyone** in the Household who hasn't been removed, Infants included.

**Who can do it:** it applies to everyone who adds Guests with **Manage Households**, so you are held to it like everyone else. Only the Super Admin changes the cap (Settings).

**What you'll see**

- Adding a Guest (or creating a Household with too many) when the Household is full is refused with *"This Household already has 8 Guests, the most allowed."* (the real numbers are shown). Nothing is saved. Remove a Guest who isn't coming, or ask the Super Admin to raise the cap.
- When the cap is lowered below a Household's size, nobody is removed. The Household shows an **Over the Size Cap** warning (in the list and at the top of its screen) and can't take more Guests until it is back under. On the Households list, tick **Only those over the Size Cap** to find them all.
- A removed Guest stops counting at once, so their place can be given to someone else.

**If something goes wrong**

- *"A Household can have at most 8 Guests."* when adding a Household: you listed more names than the cap. Add the first ones, then ask the Super Admin about the rest.
- *Two of you add the last place at the same moment*: one is saved, the other sees the refusal above. Nothing is lost or doubled.

### Contacts

**What it's for:** the phone numbers (and which messaging apps each uses), email addresses and postal addresses that reach a Household, so that Invitations and messages later go the right way.

**Who can do it:** anyone with **Manage Households**.

**Steps**

1. Open the Household. Its **Contacts** are listed under the Guests.
2. In **Add a Contact**, choose the **Kind**:
   - **Phone**: type the number any way (`98450 12345`, `098450-12345`, `+91 98450 12345` are all the same number, stored as `+91 98450 12345`). A number outside India needs its `+` country code (e.g. `+44 20 7946 0958`). Tick the apps it uses: **WhatsApp** is ticked for you; untick it if they don't use WhatsApp on that number.
   - **Email**: capitals don't matter; it's stored in small letters.
   - **Postal address**: the address lines, the city and the **Country** (India unless you choose another). In India give the 6-digit **PIN code**; abroad the field becomes **Postal code**: type it as the country writes it (e.g. `SW1A 1AA`, `94105`), or leave it empty where there is none (e.g. Dubai). To move an address to another country, **Correct** it and change the Country and the postal code together.
3. **Whose is it?** says whether it is one Guest's own (a Guest Link can later go to their own number) or **The Household's**. Then **How was this given?** and **Add Contact**.
4. If the number or email is already a Contact of another Household, the app says **Also a Contact of 1 other Household: <name>** and uses the same Contact; no second copy is made. That's normal when one person (say, a son) handles his parents' family as well as his own.
5. To fix a mistyped Contact, tap **Correct**, change it and **Save**. This changes it for **this Household only**: any other Household that had the old value keeps it. Correcting also lets you change the apps and whose it is. A phone's apps belong to the number, so a change of apps shows in every Household that shares it.
6. To stop using a Contact, tap **Remove**, then **Yes, remove it from this Household**. Other Households that share it keep it.

**The Preferred Channel warning.** When a Household's Preferred Channel has no Contact to go by (WhatsApp, Signal or Telegram chosen but no phone with that app ticked; Email but no email; Post/Courier but no postal address), the Household shows **Can't be reached by …** and is marked **Can't be reached** in the list. Add the Contact, tick the app, or change the Preferred Channel, and the warning clears. Hand Delivery never needs a Contact. The warning never stops you saving anything.

**If something goes wrong**

- *"Household name is needed" (or another field named)*: fill in or correct that field; nothing was saved.
- *"That Household isn't there any more"*: it was removed, or the link is wrong. Go back to **Households** and search.
- *"You don't have permission to do this"*: your access changed. Tap **See what you can do**.
- *A Household appears twice*: move anything only the spare one has (Guests, Contacts) to the other, then remove the spare one (step 7).
- *"Phone number isn't a phone number we can use"*: check the digits; a number outside India needs its `+` and country code. *"must be a 6-digit PIN code"*: India's PIN codes have 6 digits; if the address is abroad, choose its **Country** first. *"Postal code must be up to 12 letters, digits, spaces or dashes"*: drop other characters (such as `#` or `/`). *"Country must be one of the listed countries"*: pick it from the list. Nothing was saved, and the app never repeats what you typed.
- *"Home location is a short link we can't read"*: links that start `maps.app.goo.gl` or `goo.gl` (what **Share** in the Maps app gives) hide the place. Open the short link in a browser, then copy the long link from the address bar, or copy the coordinates, and paste that. *"Home location needs a Google Maps link with the pin in it"*: a link to a place name or a search has no coordinates; drop a pin first. *"Home location is off the map"*: the numbers are the wrong way round or mistyped; latitude comes first (India's are between about 6 and 37).
- *"This Household already has that Contact"*: it's already listed, perhaps typed differently.
- *Also a Contact of another Household you didn't expect*: check with the family; if it's a mistake in the other Household, open that one and **Correct** or **Remove** it there.

### Seeing Contact corrections

**What it's for:** an Inviter may fix, add or remove a Contact of a Household in their Circle. You can see what they changed, so a wrong number never goes unnoticed.

**Who can do it:** anyone with **Manage Households**, for a Household in your reach.

**Steps**
1. Open the Household. Under **Contacts**, **Contact corrections** lists each change, newest first: *Fixed phone*, *Added email*, *Removed postal address* or *Changed phone* (apps or owner only), with **From**, **To**, who did it and when.
2. If a correction is wrong, **Correct** the Contact yourself above (that is a normal Admin change and is in the Household history).

**If it goes wrong:** *"No Inviter has corrected a Contact of this Household"* just means nothing has been changed through a Circle. A Household you can't open is outside your reach. The record is only ever shown here, never in logs.

### Managing an Inviter's Circle

**What it's for:** an Inviter's **Circle** is the Households they can help and send to. Normally that is every Household accepted under them. You can also put any accepted Household in their Circle (for example a nephew an elder wants to send to), mark one Household as their **Own Household**, and take such entries out again.

**Who can do it:** anyone with **Manage Circles** (every Admin has it by default; so does the Super Admin).

**Steps**
1. Tap **Inviters' Circles** on Home (it opens People). Each person shows how many Households are in their Circle and their Quota.
2. Tap the person. Each Household shows its reason: *Accepted under them*, *Their own Household* or *Added by an Admin*.
3. **Add a Household**: type at least two letters of a name, phone number or email, then tap **Add** next to the family.
4. **Make Own Household** marks that family as theirs. A person has one Own Household: marking another replaces the first.
5. **Remove** takes out an entry you or another Admin added (or the Own Household). The Inviter loses access on their next request. The record stays: who added it, who removed it, and when.

**If it goes wrong:** *"That Household is already in this Circle"*: it is accepted under them or already added. *"That Household is here because it is accepted under them"*: it can't be removed here; change its Proposer instead. *"They are deactivated"*: nothing can be added to a deactivated person's Circle, but entries can still be removed. A Household that is only proposed can't be added until it is accepted.

### Changing a Proposer

**What it's for:** when an Inviter is deactivated or hands a family over, so someone follows up with it. A deactivated Inviter's waiting proposals stay in their Admin's queue and their accepted Households stay counted against their Quota until you change the Proposer.

**Who can do it:** anyone with **Manage Circles**.

**Steps**
1. Open the Household (**Households**) and tap **Change Proposer**.
2. Choose the new Proposer (only active people who may propose are listed, with their Quota use) and tap **Change Proposer**.
3. The Household leaves the old Proposer's Circle and Quota and joins the new one's, on their next request.

**If it goes wrong:** *"This would take the proposer over their Invitation Quota"*: nothing changed; ask the Super Admin to raise their Quota or choose someone else. *"They are already the Proposer"*: pick another person.

## Health Notes

A **Health Note** tells the few people looking after a Guest on the wedding days (a Coordinator at a pickup, the hotel desk lead) that the Guest is Diabetic, has High BP or another condition, with a short note. It is health data, so it is kept apart from everything else, shown only to people the Super Admin trusts with it (**View Health Notes**), and every look is recorded.

### Recording a Health Note on a Guest's behalf

**What it's for:** a relative phones and tells you about a condition. Guests can add their own on their link (see the Guest manual); this is for those who don't use it.

**Who can do it:** anyone holding **Enter RSVPs**, for a Household they can see (Admins: every Household).

**Steps**

1. Open the Household and find the Guest. Tap **Add or replace Health Note**. Every Guest shows this button, whether or not they already have a note, so the screen never gives anything away.
2. The **Health Note consent** appears first. **Read it to the Guest before they tell you anything about their health.**
3. Say who agreed: the Guest themself if they're an adult; for a child, pick the parent or other adult of the same Household who agreed for them. Tick that you read it and they agreed. The form opens only then.
4. Tick Diabetic, High BP and/or Other, and write a short note (up to 4,096 characters; Other needs a note). Practical words help most, e.g. "needs a snack by 11 if lunch runs late".
5. Tap **Save**. You see **Health Note saved** once. You won't see the note again, unless the Super Admin has given you View Health Notes.

To change a note, record it again: the new one replaces the old one, with a fresh consent.

**Don't** put conditions in the Guest's Staff Note or anywhere else: only here are they protected.

**If it goes wrong:** "The consent wording changed" means the screen is out of date: reload and read the new wording. "A child can't agree for themself" or "Choose an adult of this Household": pick the right person. If the Guest isn't found, the Household may be outside what you can see; ask an Admin.

### A child's details on the family's own link

On a Household Link or a grown-up's Guest Link, nothing optional about a child can be entered until an adult of that Household agrees there (**Give consent for …**, which is *guardian consent*). You don't do anything for it, and you can't give it for them on their link. If a family says they can't add a child's Health Note, ask them to tap **Give consent for …** first. If they take the consent back (**Your consents**), the child's birth date or age, Diet, Food and Access Needs and Health Note are deleted at once; the child stays on the list, still counted as a **Child** with no age, and the Household history says **Child's age, food and access needs deleted**. Don't type the details back in unless the family asks you to. Entering an age again sets their Age Group from it.

Recording on a child's behalf from your own screens is unchanged: you still pick the parent or other adult who agreed.

### Withdrawing a Health Note when a Guest asks

**What it's for:** a Guest can take their Health Note back at any time on their link, or they can ask you.

**Who can do it:** anyone holding **Enter RSVPs**, for a Household they can see.

**Steps:** open the Household, tap **Withdraw any Health Note** on the Guest, and confirm. Any note is deleted at once. You see the same "Done" message whether or not there was one, because nobody without View Health Notes may know whether a Guest had a note.

### What holders of View Health Notes see

People the Super Admin has given **View Health Notes** see a **Show Health Note** button on each Guest, and a **Health Notes** list on the home screen: the conditions, the note, who agreed and when, and who entered it on the Guest's behalf. A note a family added on its own link shows **Added on a Household or Guest Link** instead. Links never show what a note says, only that one is saved. Every look is recorded, and the Super Admin reads the record. Everyone else sees no sign, icon or count anywhere that a Guest has a note.
## Invitations: who is asked to which Ceremony

**What the Household sees:** its Household Link shows its own name, its Guests with their Age Group, and only the Ceremonies each is invited to, with day, time, venue and city; never Staff Notes, Contacts, costs or another Household.

**What it's for:** not everyone is asked to everything. A **Household Invitation** asks a whole Household to one Ceremony: every Guest in it, including anyone added later. The Household Link, sends and Headcounts all follow what you set here.

**Who can do it:** anyone with **Manage Invitations** (Admins by default; the Super Admin), for a Household in your reach. Only accepted Households can be invited.

### Inviting a Household to a Ceremony

1. Open the Household. The **Invitations** section lists every Ceremony, including ones still *Date to be announced*, each marked **Invited** or **Not invited**.
2. Tap **Invite** under a Ceremony. It now says **Invited** and how many of the Household's Guests that covers ("All 4 Guests"), and who invited them.
3. Tapping **Invite** on one already invited changes nothing.

### Ending an Invitation

1. Under an invited Ceremony, tap **End Invitation**.
2. The app asks you to confirm and reminds you the Invitation **may already have been sent** to the family. Tap **Yes, end it**, or **Keep the Invitation**.
3. The Household is no longer invited. You can invite it again later; both changes stay in the history.

### Leaving someone out (Exclusions)

**What it's for:** the men of a family are not asked to a women-only Haldi, but the rest of the Household is.

1. Under a Ceremony the Household is invited to, **Leave out (Exclusions)** lists its Guests with a tick each.
2. Tick a Guest to leave them out of that Ceremony. Their name is struck through and the count changes ("3 of 4 Guests").
3. Untick to undo it. Both are in the history ("Left out of a Ceremony", "Exclusion ended").

You can only leave someone out of a Ceremony the Household is invited to. Leaving **everyone** out is refused: end the Household's Invitation instead, so the record says what you meant. Ending a Household's Invitation also ends its Exclusions, so inviting it again starts with nobody left out (the old ones stay in the history).

### Inviting one Guest alone (Individual Invitations)

**What it's for:** a colleague comes to the Reception without their family.

1. Under a Ceremony the Household is **not** invited to, open **Invite someone alone**.
2. Tap **Invite alone** next to the Guest. They are now invited to that Ceremony; nobody else in the Household is.
3. **End** next to their name takes it back. Both are in the history ("Invited alone to a Ceremony", "Own Invitation ended").

**One reason per Guest:** each Guest is invited to a Ceremony for one reason. You can't invite someone alone who is already covered by the Household's Invitation, or who is left out of it (untick the Exclusion instead), and you can't leave out someone invited alone (end their own Invitation first). If you invite someone alone and later invite the whole Household, their own Invitation stays and shows **also covered by the Household Invitation**, so ending the Household's Invitation later doesn't drop them. People the family adds itself never get anyone's Invitation to come alone.

### People added later

A Guest added to an invited Household, by you or (later) by the family through its link, is invited to that Household's Ceremonies straight away. There is nothing to remember. A removed Guest or Household is never counted as invited.

If that Ceremony has Exclusions, the new Guest is marked **Added after the Invitation**, so you can decide whether they should be left out too (a new brother on a women-only Haldi). Tick them to leave them out, or tap **Looked at it** to clear the mark once you've decided they come.

### Who is invited to a Ceremony, and inviting many at once

**What it's for:** checking the guest list per Ceremony, giving the venue a number, and "everyone on the Bride's Side to the Reception" in one go.

1. Open **Ceremonies**, tap a Ceremony, then **Who is invited**.
2. The top shows how many Households and Guests are invited, by Side, and how many are left out or invited alone. This is a **ceiling, not a Headcount**: it is everyone asked, before anyone answers. It counts only Households you can reach.
3. Below, **Invited Households** lists each with how many of its Guests are invited; tap one to open it. A Household whose invitation the Super Admin set shows **Set by the Super Admin** with the date: you can't change that row here (see below).
4. To change many: under **Invite or uninvite many** choose **Invite** or **Uninvite**, then narrow by **Side**, **Home city** and/or **Only Households invited to no Ceremony yet**. Tap **Preview**.
5. The preview says what will happen ("42 Households, 156 Guests; 3 already invited") and names the Households it skips. Tap **Invite 42 Households** (or **Uninvite**) to do it, or **Cancel**.
6. It all happens or none of it does. Each Household gets its own history entry. Uninviting in bulk also ends those Households' Exclusions, as a single uninvite does.

**If it goes wrong:** *"Something changed since the preview, so nothing was done"*: someone changed one of those Households in between; tap **Preview** again. To find accepted Households nobody has invited anywhere, tick **Only those not invited to any Ceremony** on the Households list.

### Default Invitations

**What it's for:** a Ceremony everyone gets (most often the Reception), so nobody has to remember to invite each newly accepted family.

1. Open the Ceremony's **Who is invited** screen. Under **Default Invitation**, tap **Turn on Default Invitation**.
2. Choose **Turn on and preview the others** to also invite the Households already accepted: you see the usual preview ("42 Households, 156 Guests; 3 already invited") and tap **Invite** to apply it all at once. Or choose **Turn on for new ones only**.
3. From now on every Household accepted (from the Acceptance Queue, or one you add directly) is invited to this Ceremony at once. Its history says "Invited to a Ceremony" by Default Invitation.
4. **Turn off** stops that for families accepted later. Nobody already invited is uninvited.

It is off for every Ceremony until someone turns it on.

### "Set by the Super Admin"

An Invitation, an Exclusion or someone invited alone can show **Set by the Super Admin** with a date. The Super Admin decided it: the control is read-only for you ("Only the Super Admin can change this"), ending the Household's Invitation is refused while one of its Exclusions is set by them, and a bulk change skips that Household and lists it as overridden. Ask the Super Admin if it should change.

**If it goes wrong:** every invite and ending is in **Household history** ("Invited to a Ceremony", "Invitation ended", with the Ceremony, who and when). A Household you can't open is outside your reach or not accepted yet. *"This Household isn't invited to that Ceremony any more"* means someone ended it first: refresh the screen. *"That would leave everyone in the Household out"*: end the Household's Invitation instead.

## Seeing who's coming

**What it's for:** knowing who is coming to which Ceremony, who hasn't answered, and who told us.

**Who can do it:** anyone holding **Record Attendance** (Admins have it from the start) or **Enter RSVPs**, for a Household you can see.

**Steps**

1. Tap **Households** on the home screen and open the Household.
2. Scroll to **RSVP**. Each Ceremony lists the Guests invited to it, each marked **Attending**, **Not attending** or **Not answered yet**. Someone left out of a Ceremony isn't listed under it.
3. Under each answer you see where it came from: the **Household Link**, a Guest's **Guest Link**, or the member of staff who recorded it, how they heard it and the date.

With only **Request Assistance** you see the stay, travel and ride sections below, but not who answered what about attendance.

**If something goes wrong:** *there is no RSVP section*: you hold none of these Permissions; ask the Super Admin. *"Nobody here is invited to a Ceremony yet"*: the Household has no Invitation, so there is nothing to answer.

## Seeing stay answers and requests

**What it's for:** knowing when each Guest arrives and leaves, who wants a stay arranged, and where that request stands.

**Who can do it:** anyone holding **Request Assistance** (Admins have it from the start) or **Enter RSVPs**, for a Household you can see.

**Steps**

1. Open the Household and scroll to **RSVP**, then **Travel and stay** below the Ceremonies.
2. Each Guest shows their **Stay Window**, their **Stay Need** (Host-arranged, Self-arranged or Not needed, or not answered yet) and who answered.
3. A badge shows the Assistance Request: **Requested** (asked, waiting for a decision) or **Withdrawn** (no longer asked: they changed the answer, or are no longer coming). A request is not a booking; say so if the Household asks.

The Household gives these answers on its link; you can't enter or change them here yet.

**If something goes wrong:** *no Travel and stay section*: nobody has answered or is coming yet, or you don't hold the Permission. **Doesn't cover every day they are attending** under a Guest (attendance, an Invitation or a date changed after they answered): ask the Household to update the dates on its link.

## Reading Travel Needs and stale legs

**What it's for:** seeing which parts of each Guest's journey the families are asked to arrange.

**Who can do it:** anyone holding **Request Assistance** (Admins have it from the start) or **Enter RSVPs**, for a Household you can see.

**Steps**

1. Open the Household and scroll to **RSVP**, then **Travel Legs** below **Travel and stay**.
2. Each Guest's journey is listed in order, leg by leg (from their **home city** through the Ceremony cities and back), with **Host-arranged**, **Self-arranged**, **Not needed** or **not answered yet**, and who answered.
3. **Requested** means they are waiting for a decision; **Withdrawn** means they no longer ask.
4. A leg marked **No longer part of their journey** (a *stale* leg) was answered before a Ceremony's date or city, or their attendance, changed. The Household no longer sees it. Its request is withdrawn the next time something about that Guest's RSVP is saved; until then don't act on it, and ask the Household to check the new legs on its link.
5. **Answered as … before it was split** means a Gateway now divides a leg they had answered; both parts carry that answer until the Household changes them.

**If something goes wrong:** *a journey has no legs from or to home*: the Household has no **Home city**. Add it under **Edit Household** and the legs appear; ask the Household to answer them.

## Recording attendance from a phone call

**What it's for:** a Household tells you who is coming, by phone, face to face or in a message, and you enter it for them.

**Who can do it:** anyone holding **Record Attendance** or **Enter RSVPs**, for a Household you can see. This records attendance only: it shows and changes nothing about travel, stays, bookings or costs.

**Steps**

1. Open the Household and scroll to **RSVP**. Tap **Record attendance**.
2. Pick **How did you hear?**: **By phone**, **In person** or **By message**.
3. Tap **Attending** or **Not attending** for each Guest and Ceremony they told you about. Leave the rest. **Everyone is coming to everything** fills every row, ready to change the exceptions.
4. Tap **Save attendance**. The answers show your name and how you heard. The Household sees your name against them on its link page, and may change them.

**If something goes wrong**

- *"Choose how you heard it"*: pick one at the top of the RSVP section, then save again.
- *An answer is greyed out and marked as set by the Super Admin*: only the Super Admin can change it. Ask them.
- *"Not saved, because the Super Admin set it"*: the Super Admin set that answer while you were recording. Your other choices were saved; the message names the ones that weren't. Ask the Super Admin if it should be different.
- *"Who is invited has changed"*: the Invitation changed while you were typing. Check the rows and save again.
- *You recorded the wrong answer*: record it again with the right one. The Household history keeps both.

## Reading Transfer Needs

**What it's for:** seeing which local rides a Household has asked for: when they arrive, to and from each Ceremony, and when they leave.

**Who can do it:** holders of **Request Assistance** or **Enter RSVPs**, for Households within their reach.

**Steps**

1. Open the Household and scroll to **RSVP**, then **Transfer Needs**.
2. Each Guest's rides are listed by Ceremony, with **Needed** (the typed place, city and time), **Not needed** or **not answered yet**, and who answered. A place is as the Household typed it; it isn't a map pin yet.
3. **Requested** means they are waiting for a decision; **Withdrawn** means they no longer ask.
4. A ride marked **No longer attending** (a *stale* answer) is for a Ceremony that Guest no longer attends or isn't invited to. The Household no longer sees it. Don't act on it.

The place and time are personal details: use them only to arrange the ride. They are not shown in the Household's history.

**If something goes wrong:** *no Transfer Needs section*: you don't hold either Permission, or nobody there is attending a Ceremony with a date. *The wrong place or time*: ask the Household to correct it on its link.

## The RSVP summary

**What it's for:** how many to expect at each Ceremony, and which Households still need a call.

**Who can do it:** anyone holding **Record Attendance** or **Enter RSVPs**, over the Households they can see.

**Steps**

1. Tap **RSVP summary** on the home screen.
2. Each Ceremony shows **Attending**, **Not attending** and **Not answered yet**, counting each invited Guest once.
3. Below, each Household shows **All answered**, **Partly answered**, **Not answered** or **Not invited**, with how many answers are in. Tap one to open it and record what you hear.

**If something goes wrong:** *a Household or a count is missing*: the summary covers only the Households you can see; ask the Super Admin about your reach. These are counts of answers, not a Headcount for caterers.

## The Invitation Message: card and wording

**What it's for:** every family gets the same message in its own language. You write it once, in English, so it sounds like your family. The app translates it into Kannada, Tamil and Hindi. The **card** that goes with every Invitation is the Ceremony Asset marked **Shared by default** (see [The card](#the-card-hero-asset) below); it isn't chosen on this screen.

**Who can do it:** anyone with **Manage Invitations** (Admins by default; the Super Admin). Correcting a translation also needs **Edit Translations**.

**Change the wording**
1. On the home screen, tap **Invitation Message**.
2. Edit any of **Email subject**, **Greeting**, **How the Ceremonies are introduced**, **Before the Household Link** and **Closing line**. The words in curly brackets must stay where they are shown: `{household_name}` (the family's name), `{ceremonies}` (their list of Ceremonies), `{link}` (their Household Link) and `{sender_name}` (who is sending).
3. Tap **Save wording**. Messages made from now on use it, including Bulk emails still waiting to go. Messages already sent don't change, and the app records which version each send used.
4. **Use the original …** puts a line back to the app's own wording; save to keep it.

**Preview it**
1. Under **Preview**, choose a Household. Only Households in your reach that are invited to a Ceremony are listed.
2. It opens in the family's language; tap **English**, **Kannada**, **Tamil** or **Hindi** to see the others. `{household_link}` stands for the family's own link: a preview never makes one, so no earlier link stops working. The card links are there too, exactly as that Household's message will have them (one card, or one for each Ceremony if **Send each Ceremony's card separately** is ticked).

**Correct a translation:** in the preview, choose the language and tap **Correct the greeting** (or another line). This opens that line on **Translations** (see *Correcting a translation*). Come back and preview again.

**If it goes wrong**
- *"Keep {…} in this line."* or *"Only … can be used in this line."*: put the placeholder back, or remove the one that doesn't belong. Nothing was saved.
- *"The English changed after these translations were corrected"*: families still read the old correction. Open that line and correct it again, or put it back to the machine translation.
- A line shows in English in another language: it isn't translated yet. Open it on **Translations** and tap **Translate again**.

### The card (Hero Asset)

**What it's for:** the wedding card goes with every Invitation. There is no separate setting: the **Hero Asset** is the Ceremony Asset marked **Shared by default** on the Ceremony's **Assets & links** ([Ceremony Assets](#ceremony-assets-and-links)).

**Who can do it:** marking an asset needs **Manage Invitations**. Anyone who can send an Invitation can choose whether a Household gets each Ceremony's card separately.

**Which card goes**
- Normally: the Shared-by-default asset of the **first Ceremony the Household is invited to**, in the message's language (else *Any language*, else English).
- For a Household with **Send each Ceremony's card separately** ticked: the Shared-by-default asset of every Ceremony it is invited to.

**Steps**
1. Open **Ceremonies**, the Ceremony, **Assets & links**, and tap **Make Shared by default** on its card (one for each language you have).
2. Do this for every Ceremony, so that each has a card of its own to send.

**If it goes wrong**
- *"No card is set for …" on the send sheet:* that Ceremony has no Shared-by-default asset in the message's language, *Any language* or English. The message and link still send. Mark one and open the sheet again.

## Sending an Invitation

**What it's for:** to send a Household its Invitation from your own email, WhatsApp, Signal or Telegram, with the message already written in its language.

**Who can do it:** anyone with **Send to Circle** (Admins by default, for the Households within your reach). A Household must be accepted and invited to at least one Ceremony, and have an email address or a phone number ticked for WhatsApp, Signal or Telegram. One adult can also be sent [their own link](#sending-one-guest-their-own-link).

**Steps**
1. Open **Households** (or **My Circle**) and tap the Household. Scroll to **Invitation** and tap **Send Invitation**.
2. The message appears: the Household's name, its Ceremonies (or *Date to be announced*), its own Household Link and your name. It names no Guests. Choose another **Language of this message** if you like.
3. Check **Channel**. Only the ways this Household can be reached are listed, with their Preferred Channel chosen first. If there is more than one number or email address, pick one.
4. Tap the button for that Channel, then press **Send** in the app that opens. The send is recorded when you tap: the app can't know whether you pressed Send.
    - **Email:** **Open in my email app**. The address, subject and message are filled in.
    - **WhatsApp:** **Open in WhatsApp** opens their chat with the message typed in, on your phone or in WhatsApp Web on a computer.
    - **Telegram:** **Open in Telegram** shows Telegram's share screen with the message. You pick their chat; their number is shown above the message. The Household Link appears twice, which is harmless.
    - **Signal on a phone:** **Share to Signal** copies the message and opens your phone's share sheet. Pick Signal, then their chat. If only an empty chat opens, paste the message.
    - **Signal on a computer:** **Copy the message and open Signal** copies the message and opens Signal on their number. Paste it into the chat.

**The card** ([which card](#the-card-hero-asset)). The sheet shows which card goes; tap its name to look at it.
- **On a phone that can share files**, for WhatsApp, Signal and Telegram: **Share the card and message** opens your phone's share sheet with the card file and the message. Pick the app, then their chat, and press **Send**. The message is also copied: if only the card arrives, paste it.
- **On a computer, on a phone that can't share files, and for email**, the message carries a link to the card.
- To skip the share sheet and open their chat directly, tap **Send a link to the card instead**.
- **Send each Ceremony's card separately** (on the sheet, or under **Invitation** on the Household): for relatives who don't follow links, one card goes for each Ceremony they are invited to. It is remembered for the Household and shown in its history.
- **A shared card is recorded as soon as you tap Share**, before you pick an app. If you close the share sheet, tap **I didn't send it**.
- *"Couldn't attach the card":* the app has marked that try **Not sent** and the message now has a link instead; tap to send it.
- *"Couldn't get the card file":* the message has a link instead; tap to send it.

**Making a message replaces the old link.** A link is shown only once, so every new message carries a new Household Link and the link in earlier messages (or one copied from **Links**) **stops working**. If the Household already has a working link, the app says so and waits for you to tap **Write the message**. Don't write a new one unless you mean to send it. Sending again is allowed; the app shows who sent it last and when.

**If it goes wrong**
- *You didn't press Send:* tap **I didn't send it** (on the sheet or in the history). The Household goes back to **Not sent**; both events are kept. The link you made still replaced the older one, so send again soon.
- *You changed the language or the card choice after tapping:* **I didn't send it** stays. Opening the app again with the same message, Channel and number is the same send; if what goes has changed and you tap again, that is recorded as another send.
- *"Not recorded yet":* you were offline. It is kept on your phone and recorded once when you're back online and open the app, signed in as yourself.
- *"This Household isn't invited to any Ceremony yet":* an Admin has to invite it first.
- *"This Household can't be messaged":* they have no email address and no number ticked for WhatsApp, Signal or Telegram. Add one (or tick the app on their number) under Contacts, or give the Invitation by Hand Delivery or Post/Courier.
- *The app didn't open:* check it is installed (for Signal and Telegram) and that your browser didn't block a pop-up, then tap the button again: it is still the same send. Or tap **Copy the message** and paste it into the chat yourself.
- *The chat opened but the message is missing:* tap **Copy the message** and paste it. On a computer, sign in to WhatsApp Web, Signal or Telegram first, then tap again.
- *"Couldn't copy the message":* press and hold the message on the screen and copy it.
- *A TEST note:* this is the test copy of the app. It only fills in allow-listed email addresses and never puts a phone number in a link (the note shows when the card goes as a file too): type your own address, or pick your own chat. For Signal on a computer it only copies the message, so open Signal yourself.

## Send Runs

**What it's for:** to send many Invitations one after another, or to cover for an Inviter who is travelling.

**Who can do it:** **Send to Circle** (Admins by default, reaching every Household with **Reach every Household**). Covering one Inviter from Sending progress also needs **Manage Invitations**.

**Steps**
1. For every Household you reach: on **Households** tap **Start a Send Run**.
2. For one Inviter's Households: open **Sending progress**, tap a count on that Inviter's card, then **Start a Send Run for these**. The run takes exactly that status (for **Not sent** and **Some sent**, only what hasn't been sent; any other status is a resend). A run over every Household takes the not sent and the Some sent, offering only those not yet reached ([when a Household is done](inviter.md#when-a-household-is-done)).
3. Walk it as the [Inviter manual](inviter.md#send-runs) describes: send, come back, **Skip**, **I didn't send it**, **Pause**, **Finish**. The message carries your name, not the Inviter's.

**If it goes wrong:** *This Send Run is finished:* it was finished, perhaps on another device; tap **Start another run**. *You already have a Send Run open:* finish it first, then start the one you wanted. A resend gives the Household a new link, so the Inviter's earlier one stops working; **Skip** leaves it. A Bulk email still waiting for that Household is then cancelled.

## Sending one Guest their own link

**What it's for:** to send one adult in a Household their own Invitation, for example someone who has only a phone, or whose Bulk email bounced. It greets them by name, lists only their Ceremonies and carries their own **Guest Link**. The introduction, subject and closing line are the ones staff wrote under **Invitation Message**; the greeting and link lines are the personal ones.

**Who can do it:** anyone with **Send to Circle** (Admins by default, for the Households within your reach). The person must be an adult, invited to at least one Ceremony, with an email address or a phone marked for WhatsApp, Signal or Telegram that is **their own** (**Whose is it?** under Contacts). A child has no link of their own.

**Steps**
1. Open the Household, scroll to **Invitation** and tap **Send to** *their name*. (No button for someone means they aren't invited yet or have no Contact of their own.)
2. If their own link, or the Household's own message, was already sent, the sheet says by whom, when and on which Channel; you can still send. If they already have a working Guest Link, the app warns that a new message stops it. Tap **Write the message** only if you mean to send it.
3. The sheet is the same as for [the whole Household](#sending-an-invitation): choose the **Channel** (Email, WhatsApp, Signal or Telegram, whichever their own Contacts allow), the number or address if they have more than one, and the language. The card goes the same way too, for their Ceremonies only.
4. Tap the button for that Channel and press **Send** in the app that opens.

The send is recorded when you tap, and the **Dispatch history** says who it was for. Their Guest Link is separate: the Household Link and other people's links keep working.

**If it goes wrong**
- *You didn't press Send:* tap **I didn't send it**.
- *"Not recorded yet":* you were offline; it is recorded once when you're back online.
- *The message didn't appear in the app:* tap **Copy the message** (or press and hold it) and paste it into the chat.
- *No number or address filled in, with a TEST note:* this is the test copy of the app. Pick your own chat or type your own address.

## Seeing who has been sent

**What it's for:** so nobody is missed or sent twice by accident.

**Who can do it:** anyone with **Send to Circle**, for the Households they can open.

**Steps**
1. **The Households list (and My Circle)** shows each Household's **Invitation status**: **Not sent**, **Some sent** ([when a Household is done](inviter.md#when-a-household-is-done)), **Sent (Personal, not confirmable)**, and, for [Bulk sends](#bulk-send-emailing-many-households-at-once), **Queued**, **Sent**, **Delivered** or **Bounced or complained · send personally** (a cancelled or failed email counts as not sent). A Household with several addresses shows as bounced only if none of them got it, even across different sends (one Guest's bounced email doesn't hide that the Household was reached, but an earlier send with no address, or to an address since removed, never hides a later bounce); a **Bouncing email** label still marks the Household with the bad address. On **Households**, choose an **Invitation status** (**Not sent**, **Some sent**, **Queued**, **Sent**, **Delivered** or **Bounced or complained**) to see just those; on **My Circle**, tick **Only those still to send the Invitation**.
2. Open a Household for its **Dispatch history**: who sent it, when, by what Channel, in which language and for which Ceremonies, and for a personal Bulk email, which Guest it was for.

**If it goes wrong:** someone else's send can be marked **Not sent** only by them or by an Admin with **Manage Invitations**. A Household that isn't in your reach won't open.

## Sending progress

**What it's for:** seeing how far the Invitations have got, and which Inviter needs a nudge. **Who:** holders of **Manage Invitations** (Admins by default, and the Super Admin).

1. On the home screen tap **Sending progress**.
2. **All Households** counts your Households as **Not sent**, **Some sent**, **Queued**, **Sent**, **Delivered** and **Bounced or complained**. **By Inviter** shows the same for each Proposer. The counts cover only the accepted Households within your reach (every one if you have **Reach every Household**, else your Circle).
3. Tap a count to see exactly those Households, with each one's Proposer and status. Tap a Household to open it (needs **Manage Households**) and **Send Invitation**, or tell its Inviter.

**If it goes wrong:** *You don't have permission* means you lack **Manage Invitations**; ask the Super Admin. A count that looks old was taken when the screen opened: go back to **Sending progress** to count again. A Household you expected but can't find is not accepted yet or is outside your reach.

## Bulk send (emailing many Households at once)

**What it's for:** emailing the Invitation to many Households in one go, from the Sending Account. Everything is in the Household's Preferred Language, with the invitation card (as a link). One email goes to each of its email addresses. A set sent like this is a **Bulk Run**.

**Who gets which link** depends on whose address it is (the **Whose is it?** choice under Contacts):

| The address | What it gets |
| :-- | :-- |
| An adult Guest's own, who is invited to a Ceremony | A **personal** Invitation: greets them by name, lists only their Ceremonies and carries their own **Guest Link** |
| No one Guest's (**The Household's**) | The Household's message: its name, every Ceremony it is invited to and the **Household Link** |
| Owned by someone who is now a minor, was removed or is invited to nothing | Treated as the Household's |

Guests with no email of their own get nothing separate. If two Guests share an address, set it to **The Household's**.

**Who can do it:** the Super Admin, and anyone the Super Admin grants **Bulk Send** (no Role has it by default; Admins ask for it). You see and email every accepted Household if you also have **Reach every Household** (Admins do); otherwise only your Circle.

**Steps**
1. On Home, tap **Bulk send**.
2. Choose who: **Side**, **Inviter**, **Ceremony**, or **Only Households with an email address**. Unless you tick **Send again to Households already sent**, a run never replaces a link already sent. A Household sent only Guest Links gets emails only for those still left to reach (the same people **Some sent** counts), so a child's or an uninvited adult's own address gets nothing. Once a Household has been sent its Household Link, by any Channel (Email, WhatsApp, Signal, Telegram, by hand or by post), the Household is done and left out; so are an address already emailed and a Guest already sent their link. The one exception: if you add an adult Guest's own email **after** the Household Link went, the next run sends that Guest their own link. An email that was already there when it went doesn't count, even if you say whose it is later. Proposed Households and Households invited to no Ceremony are never included. Tap **Preview**: nothing is sent and no link is made.
3. Read the preview: how many are **personal** and how many carry the **Household Link**, with a sample of each and, under **Who gets it**, each address's link; how many are left out; how many emails go within 24 hours and how many wait; the Sending Account (on Gmail there is no delivery or bounce status, and replies land in the Gmail inbox, not the Triage Inbox); one Household's email as it will read; who has **No email address** and which addresses are **Bouncing, complained or unsubscribed** (none of these is emailed: hand them to their Inviter).
4. **Links.** A link is shown once and never stored, so every Bulk Run makes new ones: a Household Link for the Household's addresses and a Guest Link for each personal email. If one was already working (from an earlier email, a copied link or a Personal send), **the earlier link stops working** once the new email goes. This matters most with **Send again**. The preview says how many Households and Guests this affects. Each email carries its own address of the same new link: all of them work, and revoking the link stops them all. If someone makes or revokes that link (a Personal send, or under **Links**) after you tap **Send** and before its email has gone, that email is **Cancelled** and says why, so the newer link keeps working. If an address changes hands while waiting (its owner is changed, or they are no longer invited), its email is cancelled. The next run picks it up, unless it would now take a Household Link that has already gone: then tick **Send again**. A Guest's own email that was still waiting when the Household was sent its Household Link some other way is cancelled too: that message did the whole Household.
5. Tap **Continue to send**, leave **Keep the app ready for the next 6 hours** ticked for an evening send (it adds a [Hot Period](#hot-periods-keeping-the-app-ready)), and tap **Send**.
6. The run's screen shows each address, and for a personal email who it was for: **Waiting**, **Handed over** (**Handed over to Gmail** on Gmail), **Delivered**, **Bounced**, **Complained**, **Failed** or **Cancelled**. Delivered, Bounced and Complained come only from the Wedding domain, usually within minutes; a Gmail account reports nothing after the hand-over (see [Bounced and complained addresses](#bounced-and-complained-addresses)). **Past Bulk Runs** lists every run with who started it, when, the filters and the counts. Inviters see the same status on My Circle.
7. **Cancel the waiting emails** withdraws those not yet handed over. Emails already handed over can't be taken back.

**A Bulk send evening checklist**
- A day before: preview, and give the Inviters the list of Households with no email address.
- Check the Sending Account is ready (the preview warns if not) and note how many emails will wait.
- On Gmail, check the daily budget covers the evening; the rest goes over the following days.
- Send with **Keep the app ready** ticked, then check **Hot Periods** says **Schedule in place**.
- Send a Side or one Inviter first and open the run to see it going before doing the rest.

**If it goes wrong**
- *Emails stay **Waiting**:* the worker runs every 5 minutes; tap **Refresh**. On Gmail they may be waiting for the daily budget. If nothing moves for 15 minutes, ask the Super Admin to check **Settings → Email** (a refused Gmail sign-in holds everything; nothing is lost).
- *Emails **Failed**:* open the run to see which addresses; check the address on the Household, fix it, and send again to that Household (its earlier link stops working).
- *"The list has changed since you previewed it":* a Household or address changed, or 30 minutes passed. Preview again.
- *"The Sending Account can't send at the moment":* nothing was written; ask the Super Admin.
- *An email shows **Cancelled: a newer Household Link had been made** (or **the Household Link had been revoked**):* nobody withdrew it by hand; the app did, to respect the newer change. If the family still needs it, check they got the newer link, or run a Bulk send to them again with **Send again**.
- *Sent by mistake:* cancel at once. For emails already gone, revoke the Household's link on its **Links** section if the link must not work.
- *A personal email wasn't personal:* check the address's **Whose is it?** under Contacts, and that the person is an adult and invited.
- *A Household is missing:* it may already be sent, have an email still waiting, have no email address, be invited to no Ceremony or be outside your reach.

### Bounced and complained addresses

**What it's for:** reaching the families whose email didn't arrive, or who asked for no more of them.

**Unsubscribing (Wedding domain only).** Each Bulk Invitation ends with an unsubscribe link, and many mail apps show an **Unsubscribe** button; Amazon SES runs the page behind both. It stops Bulk invitations to that address only: sign-in codes and welcome emails still go, and so does anything you send personally. A **Gmail** Sending Account has no link or button, and reports nothing.

**Who can do it:** anyone who can open the Household can see the marks; **Manage Households** (or the Household's Inviter, on My Circle) corrects the address.

- **Bouncing:** the address permanently rejected our email (often a typing mistake). It is skipped by later Bulk Runs.
- **Marked as spam** (Complained): they reported the email. Bulk email to that address stops.
- **Unsubscribed:** they used the unsubscribe link or button. Bulk email to that address stops. The mark clears only if they subscribe again on that same page; you can't do it for them.

**Steps**
1. Open the Bulk Run (or the Households list: look for **Email skipped**).
2. Open the Household. Under **Contacts** the address carries the mark.
3. Send their Invitation personally ([Sending an Invitation](#sending-an-invitation)), by another Channel if there is one.
4. For a bouncing address, ask the family for the right one and **Correct** it: the mark clears, and the next Bulk Run (with **Send again**) includes it.

**If it goes wrong:** *a mark that seems wrong* can't be cleared by hand; correct the address to a working one. *Every email stays "Handed over" for hours on the Wedding domain:* tell the Tech Deputy.

## The Triage Inbox (replies by email)

**What it's for:** many relatives answer the invitation email by pressing Reply and writing in their own words ("We are 4, coming on 13th by Shatabdi"). Those emails land in the **Triage Inbox**, so none is lost. Each one is a **Reply**.

**Who can do it:** anyone holding **Handle Replies** (Admins and Coordinators by default). Opening a Reply's Household needs that Household within your reach.

**Steps**

1. On Home, tap **Triage Inbox**. Unread Replies come first. The buttons along the top filter the list (**All**, **Unread**, **Unmatched**, **Matched**, **Resolved**) and show how many each holds.
2. A **matched** Reply shows its Household's name: the sender's email is a Contact of exactly that one Household. An **Unmatched** one came from an address no Household has, or one that several Households share.
3. Tap a Reply to read it: who sent it, when, the subject and the text. Opening it marks it Read.
4. Tap **Open Household** and record who the Reply says is coming, as if the family had told you on the phone. Staff can't enter travel or stay answers yet: for those, ask the family to fill them in on their Household Link.
5. Back on the Reply, tap **Mark Resolved**. If you resolved it by mistake, tap **Mark Unread**.

**Auto-Replies:** while the Sending Account is the Wedding domain, the app answers a new Reply by itself, so the relative knows it arrived. Nobody presses anything.

- A **matched** sender gets their Household Link and the Help Number, in the Household's language. Any link already sent keeps working.
- An **Unmatched** sender gets only the Help Number (in English, with a line each in Kannada, Tamil and Hindi), never a link.
- At most one a day per email address, and at most 100 a day for the whole wedding, of which 30 to Unmatched senders. A Reply over the limit is still filed here, but not answered: answer it yourself if it needs it. None goes to automatic emails (out-of-office, mailing lists, "no-reply" and bounce senders), to spam, or to mail that fails the sender check (DMARC).
- It goes only to the address on file or the address the email came from, never to a "reply-to" address inside the message.
- With no Help Number set, Unmatched senders get nothing: set one under **Setup** → **Help Number**.
- With a **Gmail account** as the Sending Account there are none, and the Inbox says *Replies are going to <address>'s Gmail inbox; no Auto-Replies are sent*. Read and answer those in Gmail.

**Attachments:** photos and PDFs a relative attached (a train ticket, an itinerary) are listed under **Attachments**. Tap one to open it in a new tab. The link works for 5 minutes; if it has stopped working, go back and open the Reply again. Other files (Word documents, zip files) and files over 10 MB are only named, not kept: ask the family to send a photo or a PDF instead. At most 10 attachments per Reply are kept.

**If something goes wrong**

- *An attachment won't open ("link expired")*: open the Reply again for a fresh link.
- *No Open Household button*: the Household isn't within your reach. Ask an Admin who reaches it to record the Reply.
- *A Reply says "This reply was longer than 100 KB; the rest was cut"*: the start is kept; ask the family by phone for anything missing.
- *An Unmatched Reply*: attaching it to a Household by hand comes in a later update; for now, find the family under **Households**, record what it says, then mark the Reply Resolved.
- *The Inbox stays empty*: replies arrive only while the Sending Account is the Wedding domain, at `rsvp@`, `invites@` or `updates@` on the wedding's domain. If a family says they replied and nothing shows, tell the builder. An email with a virus is never filed.

## Importing a guest list

**What it's for:** to load a family's guest list from a spreadsheet instead of typing hundreds of Guests one at a time. You upload a file, read a **preview** of exactly what would be created, and only then press **Apply**. Nothing is saved before that.

**Who can do it:** you, an Admin, and the Super Admin, with **Import Households**. Inviters and Coordinators don't see **Import a guest list**; if the Super Admin has granted it to one of them they do.

**Steps**

1. On **Households** tap **Import a guest list**, then **Download the template**. Open it in your spreadsheet. The template's first row holds the headings: `Household name`, `Guest name`, `Side`, `phone`, `email`, then the optional `phone 2`, `phone 3`, `email 2`, `address`, `city`, `postal code`, `country`, `preferred channel`, `preferred language`, `diet`, `food needs`, `access needs`, `birth date`, `age`, and the `proposer` (needed) and `status` columns explained in *Who proposes each Household* below; a family's own sheet with other headings works too (step 3).
2. Fill it in with **one row per Guest**. Rows with the same Household name become one Household (capitals and extra spaces don't matter). **Side** is `bride` or `groom` (also "Bride's side" and the like); the Household's default Side is the first Side given in its rows. Put a phone number or email on any row of the Household: the same number typed twice is one Contact. Phones can be typed any way (`98450 12345`, `+91-9845012345`, `09845012345`); a number abroad needs its `+` country code. Up to three phones and two emails a row. Household-level columns (`preferred channel`, `preferred language`, the address) can be filled on any one row of the Household; if two rows of one Household disagree it is an error. Per-Guest columns: `diet` (veg, non veg, jain), `food needs` (no sugar, low salt, satvik, vegan), `access needs` (wheelchair, no stairs, walking help), several in one cell separated by commas, usual spellings accepted ("vegetarian", "sugar free", "ground floor"…). Give a `birth date` (`15/03/2010` or `2010-03-15`) or an `age` in whole years, not both: the preview shows the Age Group (Infant, Child, Teen, Adult) that follows. Only someone holding **Enter RSVPs** can import birth dates or ages. Blank cells take the usual defaults (no Diet, English, no Preferred Channel).
3. Back on **Import a guest list** choose the file: an Excel workbook (`.xlsx`) as it is, or a CSV saved as **UTF-8** (commas or semicolons). Up to 5,000 rows, 60 columns and 4 MB (a bigger file is refused before it is sent; save fewer columns or split the sheet); the first row of the sheet must be its headings. Excel's cached values are read: a formula shows what Excel last calculated, and a formula Excel never calculated is blank. Dates come in as dates. Macro-enabled (`.xlsm`), old `.xls` and password-protected files are refused: save a plain `.xlsx` without a password.
   - **Several sheets:** the app asks **Which sheet?** (hidden sheets are marked). Import one sheet at a time; upload the file again for the next.
   - **What is in each column?** The app guesses from English headings ("Family", "Name", "Mobile", "E-mail", "Side of family", …) and shows an example from each column. Change any column with its menu, or leave it on **Ignore**. A field has one column, and **Household name**, **Guest name** and **Proposer** are needed before **Show the preview** works. Columns left on Ignore are dropped and never saved. Your choices are remembered for sheets with exactly the same headings, so uploading the master sheet again needs one tap (choices saved before the Proposer column existed need it picked once). A sheet in the template's own headings skips this step. The app keeps no copy of your file: your phone or computer sends it again when you tap **Show the preview**, so don't change or replace the file in between (the app refuses a different file with "That isn't the file you uploaded a moment ago").
4. Read the preview. The summary says how many Households will be created and how many Guests are in them. **Households with errors come first**, each saying the sheet row and what is wrong ("Row 14: Phone isn't a valid phone number"). Use **All**, **Error**, **Create**, **Update** or **Skip** (each with its count) to filter. A phone or email two Households in the file share is shown as an amber warning, not an error: check it is meant (one family's number on two Households, say), then Apply as usual. A Household with any error is left out as a whole; the others are still applied.
5. Tap **Apply** to create or propose the Households (all or none: if anything fails nothing is saved), or **Cancel** to throw the preview away. A preview you leave alone is deleted after 24 hours.

**If it goes wrong**

- A Household in error: fix the row in your sheet and upload it again. An error never half-creates a Household.
- A Household over the **Household Size Cap** is an error too ("has more Guests than the Household Size Cap allows").
- "Nothing was saved because a Household couldn't be added": something changed since the preview (for example the Size Cap was lowered). Upload the file again.
- "This preview has expired or was already used": upload the file again.
- Uploading the same sheet twice is safe: the second preview shows every Household as **Skip** (see *Re-uploading an updated sheet*).
- "The guest list changed after this preview was made" (also when a proposer's Quota, proposals or Admin changed): press **Preview again**, check the new preview and then Apply.
- A file is refused with its reason: "has macros" (save as `.xlsx`), "old Excel file" (save as `.xlsx`), "password-protected or encrypted" (remove the password and save again), "far bigger than it looks once opened" (a corrupt or hostile file), "more than 5,000 rows" or "more than 60 columns" (split the sheet), "over 4 MB".
- "Still needed: Household name, Guest name and Proposer": point a column at each before the preview can be shown.
- Health notes in a family sheet are never read: there is no health field to map to, a column headed "Health" or "Medical" is never guessed (leave it on Ignore), and every column left on Ignore is dropped and never stored. The file itself is never kept, and neither is any column you left on Ignore: the app holds only the columns you matched, until you Apply or Cancel (or 24 hours pass).

Imported Households show in each one's **Household history** as "From the family's list".

### Who proposes each Household, and Accepted or Proposed

**What it's for:** every Household on the list counts against somebody's **Invitation Quota**. The sheet says whose, and whether the Household goes straight onto the guest list or waits for an Admin's Acceptance, exactly as if that person had proposed it in the app.

**Who can do it:** anyone with **Import Households** may name any proposer. Marking a Household **Accepted** works only where you could accept that proposer's Households in the **Acceptance Queue**: for yourself and for the people who report to you. Everyone else's Households can be proposed for them, and their own Admin accepts.

**Steps**

1. Fill in `proposer` on at least one row of every Household with the **staff email** the person signs in with (capitals don't matter). They must be active and hold **Propose Households**. To propose a Household yourself, put your own email.
2. Leave `status` blank (or `proposed`) and the Household waits in the Acceptance Queue of the proposer's Admin. Put `accepted` to accept it as it is imported. A Household that waits needs at least one phone, email or postal address.
3. Read the line under each Household in the preview: "Proposed by …: waits for Acceptance", "Accepted for …" or "Accepts the proposal of …". After Apply the "Done" message says how many wait for Acceptance.

**What the preview does**

- **Quotas are counted in sheet order.** Each new Household takes one place of its proposer's Quota; the row that would go over is an Error ("this would take the proposer over their Invitation Quota (16 of 16 Households used, counting the rows above)") and so is every later one of theirs (the numbers show only for yourself and the people who report to you). Put the most important families first. A Household left out for another error takes no place. The limit holds for everyone, the Super Admin's own Households included; only the Super Admin can raise it (**Invitation Quotas**).
- **The same phone or email as somebody else's Proposed Household:** the two are **merged** into one Household, the older one, as when two people propose the same family in the app. The card names it and who proposed it. It counts for each proposer until it is accepted. The family's name, Side and preferences stay as they were; the sheet's new Guests and Contacts are added, and any already there aren't added twice.
- **A Household already accepted** is only updated: the sheet's proposer and status change nothing there. An Accepted Household never goes back to Proposed and its Proposer never changes through a sheet (use **Change Proposer** in the app). The proposer still has to be a real one, or the row is an Error.
- **Its own proposal still waiting:** uploading it again updates it (only the Guests its proposer added). If its Admin is somebody else you can't edit it, so it is a **Skip** with an amber note.

### Re-uploading an updated sheet

**What it's for:** the family keeps one master sheet and fixes it as things change (a new phone number, a newborn, a changed Diet). Upload the whole sheet again; the app finds the Households already in the app and **updates** them. It never makes copies and never deletes anyone.

**Who can do it:** the same people as importing (**Import Households**).

**How a row is matched**

- A group of rows (the rows with one Household name) is the Household already in the app when it has the **same name** (capitals and extra spaces don't matter) **and at least one Contact in common** (the same phone number, email address or postal address). A sheet cannot rename a Household: rename it in the app first. The same name with no Contact in common is a different family, so it is a new Household, and the preview warns "A Household with this name already exists but shares no phone or email" so you can check it isn't the same family.
- **If a Household's only Contact changed in your sheet** (a new phone and no old phone, email or address left on any of its rows), the app can't tell it is the same Household, so it previews as a **Create** with that warning and Apply would make a duplicate. Fix it before you Apply: keep one old Contact on the family's rows for this upload (the new phone is added beside it), or change the Contact in the app first and then upload.
- Of the accepted Households, only those you can change in the app (your **reach** for Manage Households: every accepted Household for an Admin) are matched. A row that matches none of them is then compared, by phone or email, with the **Proposed** ones still waiting: see *Who proposes each Household* above.
- A Household that was **rejected** or withdrawn is not matched: uploading its rows again proposes it again, so take it out of the sheet.
- Inside that Household a row is the same Guest when the **name** is the same (capitals and extra spaces ignored). A name that isn't there yet is a **new Guest**.

**What you see in the preview**

- **Skip**: the Household is already in the app exactly like this. Nothing will change.
- **Update**: the card lists each change as **old → new**: a Household field (Side, Preferred Channel, Preferred Language), each new phone, email or address, each changed Guest field (Side, Diet, Food Needs, Access Needs, birth date or age), and each new Guest ("New Guest: …"). Look for a wrong column here before you press Apply.
- **Error**: a group that matches **more than one** Household in the app is an Error that names them (the app never guesses which one you meant; fix or merge one of them in the app, then upload again).

**What never happens**

- A **blank cell never erases**: an empty Diet, phone or Preferred Language leaves what the app has. To clear something, change it in the app.
- Nothing is **deleted**: a Household, Guest or Contact missing from the sheet stays as it is, and an old phone number you replaced in the sheet stays on the Household next to the new one (remove it in the app if it is wrong).
- A birth date in the sheet replaces what the app has; an age never replaces a birth date the app already has.
- A Household that would pass the **Household Size Cap** with the sheet's new Guests is an Error.

**If the preview goes stale:** when someone changes one of the matched Households in the app (or adds a Household with the same name) after you made the preview, **Apply** refuses with "The guest list changed after this preview was made, so nothing was saved" and shows **Preview again**. Press it: the same sheet is checked again against the guest list as it is now. Nothing is saved until you press Apply on the new preview.

Updates show in each Household's **Household history** as "From the family's list" with the old and new values and the **Import Batch** they came from.

### Past imports

**What it's for:** to see what was loaded, when and by whom.

**Steps:** on **Import a guest list** tap **Past imports** (it is also on the "Done" screen). Each entry shows the file name, its status (Waiting, Applied, Cancelled, Expired), who uploaded it, when, and the counts (to create, to update, unchanged, with errors; after Apply, how many Households were created and updated and how many Guests written). You see your own imports only; another Admin's are theirs alone, and the Super Admin sees everyone's. The list holds counts only: no Guest, phone or email.

### What the preview's errors mean

Each error names the **row** in your sheet and the **column**. Fix that cell and upload again; the Household stays out until every error in it is fixed.

| The preview says | What it means and what to do |
| :-- | :-- |
| *Phone isn't a valid phone number* (also Phone 2, Phone 3) | Not 10 digits (after `0`, `91` or `+91`) for India, or a number abroad without its `+` country code and 8 to 15 digits. The value isn't repeated here: look at the cell. |
| *Email isn't a valid email address* | Needs something@something.tld; capitals and spaces around it are fine. |
| *Diet / Food needs / Access needs / Preferred channel / Preferred language isn't one of: …* | A word the app doesn't know. The message lists the allowed ones; use one of them or a usual synonym. |
| *Preferred channel / Preferred language differs from an earlier row of this Household* | Two rows of one Household give different answers. Keep one, or blank the other. |
| *Birth date isn't a date* / *is in the future* / *is more than 120 years ago* | Write day/month/year with a four-digit year, or 2010-03-15. |
| *Age isn't an age in whole years* | A number from 0 to 120. |
| *Age is given together with a birth date* | One or the other, on the same row. |
| *can only be imported by someone with the Enter RSVPs Permission* | Birth dates and ages need Enter RSVPs. Remove those cells, or ask the Super Admin. |
| *matches more than one Household already in the app* | Two Households in the app have this name and share a Contact with the group, so the app won't guess. Fix or merge one of them in the app, then upload again. |
| *would make a Guest who owns a Contact a minor* | The new birth date or age makes a Guest a minor, and minors can't own a Contact. Change who owns the Contact in the app first, then upload again. |
| *is the name of more than one Guest already in the matching Household* | Two Guests of the Household in the app have the same name. Rename one in the app, then upload again. |
| *Postal code isn't a 6-digit PIN code* / *Address, City is missing* / *Country isn't a country code like IN* | A postal address needs an address, a city and a PIN (India, the default) or a country code (`IN`, `GB`, `US`). All blank means no address. |
| *Side isn't bride or groom* / *Side is missing* | Every Household needs a Side on at least one row. |
| *Proposer is missing* | Every Household needs a proposer on at least one row. |
| *Proposer isn't a valid email address* | Use the person's staff email, not their name. |
| *Proposer isn't the staff email of anyone in the app* | Check the spelling, or have the Super Admin add the person first. |
| *Proposer is someone who is no longer active* / *who can't propose Households* | Name another proposer, or ask the Super Admin to reactivate them or grant **Propose Households**. |
| *Proposer / Status differs from an earlier row of this Household* | A Household has one proposer and one status. Keep one, or blank the other. |
| *Status isn't one of: proposed, accepted* | Use one of the two, or leave it blank for proposed. |
| *Status is Accepted, but you can't accept for this proposer* | Leave the status blank: the Household goes to the Acceptance Queue of that proposer's Admin. |
| *Status is Accepted, but an earlier row already accepts this Household for another proposer* | Two rows would accept one Household for two people. Leave one status blank. |
| *this would take the proposer over their Invitation Quota* | Remove Households, name another proposer, or ask the Super Admin to raise the Quota. Then upload again. |
| *this proposer already proposed a Household with the same phone or email* | The same person would hold one family twice. Use the name the app has, or correct the phone or email. |
| *A phone, email or address is missing* | A Household that waits for Acceptance needs a way to reach it. |
| *Guest name repeats a Guest already in this Household* | The same Guest twice in one Household. Delete one row. |
| *has more Guests than the Household Size Cap allows* | Split the Household or ask the Super Admin about the cap. |

The amber **warnings** never stop an import: check they are meant, then Apply as usual. They are *Phone/Email is also used by another Household in this file*, *A Household with this name already exists but shares no phone or email*, *Phone/Email is also used by …, already accepted* (an accepted Household under another name has that number, so yours will be a separate Household) and *Already proposed, and waiting for another Admin* (nothing is changed).

## "Something went wrong"

**What it's for:** when a screen breaks (a fault in the app, not something you did), the app shows **Something went wrong** with a short **Reference** (8 letters and digits, such as `3f2b8f0e`) and a **Reload** button, instead of a blank or frozen page. The app has already reported the fault to the logs on its own: what broke, on which screen, on which browser and phone, never what you typed into a form or the rest of the page's address. The reference is how the builder finds that report and the server calls just before it.

**Who sees it:** anyone, on any screen, signed in or not. Nothing to set up.

**Steps**

1. Tap **Reload**. Most faults are passing (a weak signal, an update arriving) and the screen works again.
2. If it comes back, write down or screenshot the reference and send it to the Super Admin or a Tech Deputy, with roughly when it happened and what you were doing (the screen's name, the button you pressed). Don't send names, phone numbers or other people's details: the reference is enough.

**If something goes wrong**

- *Reload shows the same message every time*: carry on from another screen or another device if you can, and send the reference as above. The builder or a Tech Deputy follows it in the logs (RUNBOOK, "Find a Something went wrong reference").
- *There is no reference on the screen*: update the app or browser and try again; send the time it happened instead.

## Planning rules

**What it's for:** the rules the Super Admin set that you plan within. The **Household Size Cap** is the most Guests one Household may hold (including people the Household adds itself), so you can tell a relative how many people their family may bring. The **Age Groups** say where Infant, Child, Teen and Adult start (at first Child from 5, Teen from 13, Adult from 18), which is why a Guest shows as, say, a Teen: it comes from their age at the first Ceremony.

**Who can see it:** every staff person, read-only. Only the Super Admin changes the rules.

**Steps:** tap **My access** on the home screen and scroll to **Planning rules**. It shows the current number every time you open it.

**If something goes wrong:** *a Guest's Age Group changed overnight*: the Super Admin moved a band, which applies to everyone at once. *The number changed*: the Super Admin changed it, and lowering it never removes anyone already in a Household; it only stops a Household above it adding more. Ask the Super Admin if you think it's wrong.

## When the Super Admin set someone's View ID Proofs

**What it's for:** the Super Admin can make the final decision about one person's View ID Proofs (a Super Admin Override). Their name then shows **Set by the Super Admin** with the date, on **ID Proofs access**.

**Who can change it:** only the Super Admin. You see the marker; you don't see why.

**Steps:** nothing to do. For that person, **Revoke** is hidden and they aren't offered under **Give View ID Proofs**. When the Super Admin lifts the override, the marker goes and you can give or take it away again as usual.

**If something goes wrong:** *"The Super Admin set this. Only they can change it."*: the Super Admin overrode it while your screen was open. Reload; ask the Super Admin if it needs to change.

## My Quota

**What it's for:** how many Households you may put forward (propose), set by the Super Admin. A Quota counts Households, not people.

**Who can see it:** you, on your own My access screen. Nobody but the Super Admin sees anyone else's Quota, and you never see another person's.

**Steps:** tap **My access** on the home screen. **My Quota** says how many Households you may put forward and whether it's *your Role's Default Quota* or *set for you by the Super Admin*.

**If something goes wrong:** *the number went down*: the Super Admin changed it. Nothing you already proposed is removed; you just can't propose more beyond it. *It says 0*: you may not propose for now; ask the Super Admin.

## Ceremonies (the programme)

**What it's for:** answering "when is it, and where?" without asking. Every Ceremony is listed with its Kind, date and start time (or **Date to be announced**), venue (or *Venue to be announced*) and city, in date order with the ones still to be announced after them. **C**, the first Ceremony's date, is at the top (or *Date to be announced* while no Ceremony has one), with how many Ceremonies still have no date. C is the earliest date among the Ceremonies that have one: a Ceremony still to be announced doesn't hold it back. Age Groups are worked out as of C, so they follow it when the Super Admin confirms a date.

**Who can see it:** every staff person, read-only. If the Super Admin grants you **Manage Setup**, you also get **Setup** on your home screen, where you can add Ceremonies and change their name and Kind (see the Super Admin manual's *Setup Panel and Ceremonies*).

**Steps:** tap **Ceremonies** on the home screen; tap a Ceremony to see its schedule.

**If something goes wrong:** *a date or venue looks wrong*: only the Super Admin sets them; propose a Schedule Change (below). *A Ceremony is missing*: ask whoever holds Manage Setup to add it.

**Ceremony names in Guests' languages:** when a Ceremony is added or renamed, its name is translated into Kannada, Tamil and Hindi by itself, so Guests read "Reception" in their own language. If a translation sounds wrong, anyone with Edit Translations corrects it on **Translations** (choose **Show: Ceremony names**; see *Correcting a translation* below). A correction is kept even if the Ceremony is renamed later; it is then marked *English changed since correction* so someone checks it still fits. Venues and cities are never translated. If the name shows *Waiting to translate* (translation was down when it was saved), tap it and **Translate again**, or leave it: the next update of the app fills it, and Guests see the English meanwhile.

**Ceremony Kinds:** each Ceremony is a Marriage (default city Bengaluru) or a Reception & Party (default Puducherry); a new Ceremony starts in its Kind's city. If you hold Manage Setup you can see them under **Setup** → **Ceremony Kinds**, but only the Super Admin changes a default city: ask them. Changing it never moves an existing Ceremony.

## Help Number and the Card QR (with Manage Setup)

If the Super Admin grants you **Manage Setup**, you also look after two things Guests rely on. Both are under **Setup**.

### The Help Number

**What it's for:** the name and phone number Guests call when they can't get into their link (an old or broken link shows "This link doesn't work") or, soon, the wedding card's QR code. It is shown in the Guest's language as *Can't get in? Call <name> on <number>*, with the number as a tap-to-call link, and in every Auto-Reply. Pick someone who can send a Household its link personally.

**Who can do it:** holders of Manage Setup (and the Super Admin). Changing it changes it everywhere at once.

**Steps:** **Setup** → **Help Number**. Type the **Name** (as Guests should see it, up to 80 characters) and the **Phone number** (any usual form: `98450 12345`, `098450 12345` or `+91 98450 12345`) and tap **Save**. To show no Help Number, tap **Clear**.

**If something goes wrong**

- *"That phone number can't be used…"*: type 10 digits, or `+` and the country code for a number outside India.
- *"Give both a name and a phone number, or press Clear."*: a Help Number needs both.
- *Guests still see the old number*: they see the new one the next time the page opens; ask them to reload.

### The Card QR for the card designer

**What it's for:** every printed card carries the same QR code with the address under it (`thedjwedding.com/card`). Guests scan it, or type the address, to reach their Household's RSVP. You download it here and give it to the card designer.

**Who can do it:** holders of Manage Setup (and the Super Admin).

**Steps**

1. Open the app at its real address (not staging) and tap **Setup** → **Card QR**. If you see a yellow **TEST** mark, you are on the test site: that code must never be printed.
2. Tap **Download SVG** (scales to any size, best for the printer) and **Download PNG** (1200 px square). Send both to the designer with the address shown under **Print under the code**, to print beneath it.
3. Ask the designer to keep the white border around the code.
4. When the printed proof arrives, **scan it with a phone before printing them all**: it must open the wedding site's Card QR page at that address.

**If something goes wrong**

- *The proof doesn't scan*: check the white border wasn't cropped and the code isn't printed too small (at least 2 cm wide); download again and resend.
- *The proof opens the test site*: the artwork came from staging. Download it again from the real app.
- *You can't see Card QR in Setup*: you need Manage Setup; ask the Super Admin.

## Places and the Unpinned queue

**What it's for:** every ride, room and journey starts and ends at a **Place**: a station, airport, hotel, venue or someone's home. A Place has a name, a city and a **pin** on the map, so cabs can be pooled by how close pickups are. You add Places by searching (so a station is one Place however many times it is picked) or, when search can't find it, by typing it. A Place with no pin is **Unpinned** and waits in the **Unpinned queue** until someone pins it; Cab Pooling skips it until then.

**Who can do it:** anyone with **Manage Bookings** (every Admin) can search, add, edit and pin Places, and sees **Setup** → **Unpinned queue**. Seeing the full **Places** list and **merging** a duplicate need **Manage Setup**, which the Super Admin grants to the Admins who do setup. Inviters and Coordinators have neither screen.

**Steps**

1. **Add a Place by search:** **Setup** → **Places** → **Add a place**, type part of its name (for example *Chennai Cen*) and tap the match. Nothing to pin: it comes with Google's pin. Picking the same place again just returns the one you already have.
2. **Add a Place Google can't find** (a village home, a new venue): **Add a place** → **Can't find it**, type the name, city and optionally the address, choose the kind, and optionally paste a **Google Maps link** or type **latitude, longitude** (for example `12.97, 77.59`). Without a pin it joins the Unpinned queue.
3. **Pin an Unpinned Place:** **Setup** → **Unpinned queue**, tap **Edit or pin** on the Place, then either paste a Google Maps link (open the place in Google Maps, tap Share → Copy link; the long `google.com/maps` form works, the short `maps.app.goo.gl` form does not) or type latitude, longitude and tap **Pin from link**, or search under **Or pin by searching**.
4. **See where a pin came from:** each Place shows **Google pin** (refreshed from Google every 25 days) or **Hand pin** (ours: Google never overwrites it). If Google has a pin in the wrong spot, paste the right one; it becomes a hand pin.
5. **Rename, fix the city or change the kind:** **Edit or pin** → change the fields → **Save**.
6. **Merge a duplicate** (Manage Setup only): **Edit or pin** on the duplicate → **Merge into** → pick the Place to keep → **Merge** → **Yes, merge**. Everything that used the duplicate uses the kept Place; the duplicate disappears from the lists.

**If something goes wrong**

- *"We couldn't read that pin"*: paste the long Google Maps link, or type two numbers like `12.97, 77.59`. A short `maps.app.goo.gl` link can't be read.
- *"Place search isn't available right now"*: use **Can't find it** and type the place; ask the Super Admin to check the Google Maps key.
- *"Another Place already uses that map place"*: you picked a search result that is already a Place. Merge the two instead.
- *You can't see Places or Merge*: you need Manage Setup; ask the Super Admin. The Unpinned queue needs only Manage Bookings.

## Hotels, Room Types and Room Blocks

**What it's for:** a **Hotel** is a Place the families hold rooms at. Each Hotel has **Room Types** (for example *Deluxe Double*) saying how many each sleeps and what it offers, and **Room Blocks**: how many rooms of a Room Type the Hotel holds on each night, and the **release date** after which it takes back rooms nobody confirmed. Nothing here books a room; it is what booking and room drafting later work from.

**Who can do it:** **Manage Setup** (which the Super Admin grants) adds and changes Hotels, Room Types and Room Blocks, from **Setup** → **Hotels**. **Manage Bookings** holders (every Admin) can read the same screen but not change it. **Usual prices** are shown and set only with **View Costs**; without it you never see them and the app refuses to save one. Inviters and Coordinators have no Hotels screen.

**Steps**

1. **Add a Hotel:** **Hotels** → **Add a Hotel**, search for the Place (or **Can't find it** and type it), tap it. A Place can have only one Hotel.
2. **Set the Hotel's details:** tap **Open** on the Hotel, tick **ID required at check-in** if the Hotel asks every Guest for ID (ID Proofs are collected only for Hotels that need them), optionally choose the **Vendor** that runs the Hotel (add it first under **Setup** → **Vendors**), set the check-in and check-out times and a note, then **Save Hotel**.
3. **Add a Room Type:** **Add a Room Type**, give it a name, how many it **sleeps** and its **Max occupancy** with extra beds (never lower than sleeps), tick its **features** (ground floor or lift access, accessible bathroom, western toilet, AC, extra bed allowed) and, with View Costs, the usual price per night and the extra-bed price in rupees, then **Add Room Type**. The features are what room drafting matches Guests' Access Needs against, so tick what the Hotel really offers.
4. **Change or retire a Room Type:** **Edit** → change the fields → **Save Room Type**. To stop using one, untick **Active**; Room Types are never deleted, so old bookings keep pointing at them.
5. **Hold rooms for a run of nights:** **Room Block** on the Room Type, then under *Hold rooms for a run of nights* enter the **first night** and **last night** (the night you sleep, so 11 to 13 Feb is three nights), **rooms held each night** and the **release date**, then **Hold these nights**. Each night is saved on its own. Entering a run that overlaps nights already held overwrites those nights.
6. **Change one night:** in the same list tap **Edit** on the night, change rooms held or its release date, **Save this night**. The other nights don't change.

**If something goes wrong**

- *"Max occupancy can't be lower than how many it sleeps"*: raise Max occupancy or lower sleeps.
- *"The release date can't be after the night"*: the Hotel's release date is on or before the first night of the run; set an earlier date.
- *"You need the View Costs permission to set prices"*: leave the price fields alone, or ask the Super Admin for View Costs.
- *"That Place already has a Hotel"*: open the existing Hotel instead.
- *"Both Places have a Hotel"* when merging Places: only one Hotel can stay on a Place; resolve the Hotels first.
- *You can't see Hotels or Add a Hotel*: Hotels need Manage Setup to change (Manage Bookings only to read); ask the Super Admin.

## Proposing a Schedule Change

**What it's for:** when the families decide a date, start time, venue or city (for example "the priest has fixed the Muhurtham for the 14th, 7:30 am"), you put it forward for the Super Admin to confirm. Nothing changes until they do.

**Who can do it:** every Admin, and anyone the Super Admin gave Manage Setup. Only the Super Admin confirms.

**Steps**

1. Tap **Ceremonies**, open the Ceremony and tap **Propose a Schedule Change**.
2. The form starts with the schedule as it is. Change only what's new: the **Date** and **Start time**, the **Venue**, the **City** (pick a suggested one so a city isn't spelt two ways). Tick **Date to be announced** if it's postponed with no new date, or **Venue to be announced** to clear the venue.
3. Write a short **Reason** (for the Super Admin) and tap **Propose**.
4. **Schedule Changes** on the home screen shows what's waiting and the status of your proposals: **Proposed**, **Confirmed**, **Declined** (with the Super Admin's note), **Withdrawn** or **Superseded** (the Super Admin made a change themselves).

**If something goes wrong**

- *"…already has a Schedule Change waiting…"*: only one can wait per Ceremony. Tap **See the waiting change**; if it's wrong, tell the Super Admin.
- *"That date has already passed. Check the year."*: dates must be today or later.
- *"A start time needs a date."*: set a date, or clear the time too.
- *"Nothing has changed."*: change at least one field.

## Hot Periods (keeping the app ready)

**What it's for:** the app sleeps when nobody uses it, so the first person to open a link after a quiet spell can wait a few seconds. A **Hot Period** tells the app to stay awake between two times: while one lasts, the app pings itself every 5 minutes, so relatives opening their links on a Bulk send evening or a wedding day are served at once. Outside Hot Periods nothing runs and nothing is paid for. Times are India time.

**Who can do it:** every Admin (the **Manage Hot Periods** Permission, which Admins hold by Role), and the Super Admin. Nobody else sees it.

**Steps**

1. Tap **Hot Periods** on the home screen. Each Hot Period shows its name, its times, a state (**Upcoming**, **Active now**, **Ended** or **Switched off**) and whether its schedule is in place (*Schedule in place: a ping every 5 minutes*).
2. To add one, fill in **Name** (for example *Bulk send evening*), **Starts** and **Ends** under **Add a Hot Period** and tap **Add Hot Period**. Start it an hour or so before people are expected; it can last up to 14 days.
3. To change one, tap **Edit**, change the name or times and tap **Save changes**. **Switch off** keeps it but stops the pings; **Switch on** starts them again. **Delete** asks first and removes it.
4. **Ceremony days** are listed first, apart from the ones you added, each under its Ceremony's name. Every Ceremony with a date has one on its day, 6:00 am to 11:59 pm, already on. You don't add or delete these: **Switch off** to skip a day, or **Edit** to change the hours. They follow the Ceremony: when the Super Admin confirms a Schedule Change to the date, the Hot Period and its pings move too (a proposed change moves nothing). A Ceremony put back to *Date to be announced*, or removed, loses its Hot Period. A day you switched off, or hours you changed, stay that way when the date moves.
5. A Hot Period that has **ended** stays in the list as a record; it can't be changed any more and no longer pings.

**If something goes wrong**

- *It says **Schedule not in place** (an amber box with **Retry**)*: the Hot Period is saved, but the app couldn't set up its pings, so it is **not** being kept ready. Tap **Retry**. If it still says not in place after two or three tries, tell a Tech Deputy and check again before the evening; the app still works, it is just cold at first.
- *"That has already ended."* or *"It has to end after it starts."*: fix the times and save again.
- *"The scheduler didn't answer, so it was switched off and not deleted."*: tap **Retry** on it, then **Delete** again.
- *A Ceremony day says Schedule not in place right after a re-seed or a date change*: tap **Retry** on it.
- *There is no Hot Periods link*: you don't hold the Permission; ask the Super Admin.

**Before a Bulk send evening:** open **Hot Periods** a few hours before and check the evening's Hot Period says **Schedule in place**.

## Vendors and Vehicle Types

**What it's for:** a list of the businesses the families hire (caterers, event organizers, decorators, hotels, cab agencies) and of the kinds of cab (Sedan, SUV, Tempo Traveller), so bookings and later costs can name them. Nothing is booked from here.

**Who can:** anyone holding **Manage Setup** (the Super Admin grants it). Holders of **Manage Bookings** can read these lists elsewhere in the app but not change them. The usual price per trip is shown and typed only by someone who also holds **View Costs**; without it you never see a price.

**Steps:**

1. On the home screen tap **Setup**, then **Vendors** or **Vehicle Types**.
2. Tap **Add a vendor** (name, kind, the cities it serves or **All cities**, a business phone and email, a note) or **Add a vehicle type** (name, seats, step-free, wheelchair-ready, cities, and the usual price per trip if you may see costs). Tap the add button at the bottom of the form.
3. To change one, tap **Edit** on its card, change it and tap **Save**.
4. To stop using one, tap **Edit**, then **Deactivate**. It stays on record (marked Inactive) and **Reactivate** brings it back. Nothing is ever deleted.

**If it goes wrong:**

- *"A vehicle needs at least 1 seat."* Type a seat count of 1 or more.
- *"A wheelchair-ready vehicle must also be step-free."* Tick Step-free as well, or untick Wheelchair-ready.
- *"Only people who can see costs may set a price."* Leave the price empty, or ask the Super Admin for View Costs.
- *"You don't have permission to do this."* You don't hold Manage Setup. Ask the Super Admin.

## Vendors and Headcounts

**What it's for:** knowing how many plates, chairs or return gifts each Ceremony needs, without counting by hand from the answers, and giving each Vendor its finalized numbers.

**Who can:** anyone holding **Manage Headcounts**: every Admin and the Super Admin, and anyone the Super Admin grants it to. Inviters and Coordinators don't see it.

**Mark which Ceremonies a Vendor serves** (**Manage Setup**):

1. Open **Setup**, then **Vendors**.
2. On the Vendor, tap **Ceremonies served**, tick the Ceremonies and tap **Save Ceremonies**.

The Ceremony's **Vendors and Headcounts** then lists the Vendor. A Ceremony can't be unticked while one of its Items is still linked to that Vendor: change the Item's Vendor first.

**Add an Item:**

1. Tap **Ceremonies**, tap the Ceremony, then **Vendors and Headcounts**.
2. Tap **Add an Item**, type a name (for example *Muhurtham lunch*) and choose its Kind: **Meals**, **Seats**, **Return gifts** or **Other**.
3. For Seats, Return gifts and Other, Infants are left out; tick **Count Infants too** if each Infant needs one.
4. If a Vendor provides it, choose the **Vendor** (only those serving this Ceremony are offered).
5. Tap **Add**.

**Read a number:** tap the Item.

- **Confirmed**: the Guests who have answered *attending*.
- **Maximum**: everyone invited, less those who answered *not attending*. Guests left out of the Invitation, and Households only proposed or removed, are not in it.
- **Expected** (the likely number): everyone attending, plus a likely share of those who haven't answered, rounded up. It is never more than Maximum.
- **Plates** (Meals): **Adult plates** are Adults and Teens, **Child plates** are Children. **Infants** get no plate: they are shown on their own line and are not in the other numbers.
- **Diet**, **Food Need** and **Side**: the same Guests split three ways. A Diet nobody has answered counts as **Veg**. A Guest with two Food Needs appears on both lines.

No names are shown, and Health Notes never change a number.

**AI suggestion:** beside Expected, an AI model may give a second number with a short reason. It appears a few seconds after the other numbers. It is only advice: nothing uses it. The AI sees **counts only** (how many Guests by Side, local or not, how they answered other Ceremonies, Diet, Food Need and age group, and the days left), never a name, Contact, address, city, Health Note or anything typed. It runs in India unless the Super Admin allows otherwise. If it says *AI suggestion unavailable*, carry on with Expected and open the Item again later; if it says the model isn't set up correctly, tell the Super Admin. No card at all means no model is set up, or everyone counted has answered.

**Why Expected is what it is:** under the three numbers, **Why this Expected number** says how many Guests haven't answered and splits them into groups. Each Household falls in the first group that fits:

| Group | Who | Starting rate |
| :-- | :-- | :-- |
| Attending another Ceremony | someone in the Household has answered *attending* for another Ceremony | 90% |
| Local, no answer yet | the Household's home city is this Ceremony's city | 60% |
| Out of town, no answer yet | everyone else, including a Household with no home city | 35% |

For each group you see the Households, the Guests, the rate and about how many are likely to come. Once five Households of the same Side, in the same Proposer's Circle, have answered for this Ceremony, the rate for that Household is averaged with how many of their Guests are attending; the line "averaged with how similar Households answered" says for how many. In the tables, the Diet lines, the Side lines and (for Meals) the adult and child plates each add up to Expected. Food Need lines don't: a Guest may have several or none.

**Tune the rates** (**Manage Headcounts**):

1. On **Vendors and Headcounts**, tap **Rates behind Expected** (or **Change the rates** on an Item; the Super Admin also finds it in **Settings**).
2. Type each rate as a whole number from 0 to 100 and tap **Save rates**.

The rates apply to every Ceremony at once, and each change is kept in the Super Admin's settings history.

**Settle the number (revise and finalize):** the Vendor gets only a **finalized** number.

1. Open the Item and, under **Headcount for the Vendor**, tap **Set the number**. The boxes are filled in from Expected: the number, Diet, Food Need and, for Meals, plates.
2. Change what you like, for example to add a margin. The parts don't have to add up to the number. **Fill in from Expected** starts again.
3. Tap **Save draft** to come back to it later, or **Finalize** to make it the Vendor's number.

**Change it after finalizing:** tap **Change**, edit the boxes, say **Why it changed** (required, up to 200 characters) and tap **Save change**. Every change is kept under **History**: who, when, from, to and your note. Don't put anything private in a note.

**Moved since finalized:** shows on the Item and in the list when Expected is now more than 5% or 5 people away from the finalized number. Read **Why this Expected number**, then change the Headcount or leave it.

**Set by the Super Admin:** the Super Admin has overridden this Headcount, so only they can change it, or edit or remove its Item, until they lift it.

**Change or remove an Item:** open it and tap **Edit** (to rename it, link or unlink its **Vendor**, or change **Count Infants too**) or **Remove**, then **Yes, remove it**. To change an Item's Kind, remove it and add a new one.

Once an Item's Headcount is finalized it can't be removed, renamed or have **Count Infants too** changed, and its Vendor can't be changed or unlinked. The one thing left is linking its **first** Vendor, so that the number reaches that Vendor's sheet. Choose with care: that link is then fixed.

**Share the Vendor sheet:**

1. On **Vendors and Headcounts**, under **Vendors**, tap **Vendor sheet**.
2. The sheet shows each Item linked to that Vendor with its finalized number, Diet, Food Need and plate counts and when it was finalized. An Item you haven't finalized says **Not final yet** and shows no number.
3. Tap **Print** (or save as PDF from the print screen) or **Download CSV**, and send it to the Vendor yourself. The app sends Vendors nothing.

The sheet has counts only: no Guest or Household names, no Side split and no health information. If you change a number after sharing, share the sheet again.

**If the Vendor sheet looks wrong:**

- *An Item is missing*: open it, tap **Edit** and choose the Vendor.
- *Not final yet*: finalize the Item's Headcount.
- *That Vendor doesn't serve this Ceremony*: mark the Ceremony on **Setup → Vendors**.

**If the numbers look wrong:**

- *Expected is too high or too low*: read the groups. Fill in Households' home cities (a missing city counts as out of town), record answers you've heard, or change the rates.
- *Maximum is too low*: check the Household is invited to this Ceremony (**Who is invited**), and that nobody is left out of its Invitation.
- *Too many Veg*: ask the families to answer each Guest's Diet, or enter it on the Household.
- *A finalized number is wrong*: use **Change** and say why; there is no way back to "not finalized".
- *"The Super Admin set this. Only they can change it."* Ask the Super Admin to change or lift it.
- *Child or Infant plates look wrong*: check the Guests' ages (a Guest with no age counts as an Adult).
- *"You don't have permission to do this."* You don't hold Manage Headcounts. Ask the Super Admin.

## Correcting a translation

**What it's for:** Guests read the app and its messages in English, Kannada, Tamil or Hindi. The other three languages are machine-translated, and a machine sometimes picks a clumsy or wrong word. If you read one of those languages, you can fix any wording in a minute, and every Guest sees your wording from then on. Nobody has to review it first.

**Who can:** anyone holding **Edit Translations**: every Admin, Inviter and Coordinator by default (the Super Admin can take it away). Privacy Notice and consent wording is marked **Legal wording** and needs **Edit Legal Translations** as well; without it you see that wording but can't change it.

**Steps:**

1. On the home screen, tap **Translations**.
2. Find the string: choose a **Language** and a **State** (for example *Machine translated*, or *English changed since correction*), and under **Show** pick *Ceremony names* or *Guest page text* if you know which it is, or type words from the English or the translation in **Search**. Each card says where the words appear (for example "Button under each Ceremony on the Household Link"), so you translate them in the right sense.
3. Tap the card. You see the English and the Kannada, Tamil and Hindi wording, each with its state.
4. Change the wording in your language and tap **Save**. "Saved. Guests now see this wording." means it is live.
5. To undo your correction, tap **Put back machine translation**. A string shown as *Waiting to translate* or *Translation failed* has a **Translate again** button.
6. **Earlier wordings**, at the bottom, shows who changed what and when, so the family can settle a disagreement about wording.

**Placeholders.** Words in braces, such as `{guest_name}` or `{ceremony}`, are filled in with each Guest's name, a Ceremony or a date. Keep every one exactly as it is in the English (you may move it within the sentence). Never translate the word inside the braces.

**If it goes wrong:**

- *"Not saved: keep every placeholder exactly as in the English: {guest_name}."* You removed or changed a placeholder. Put it back exactly as listed and save again. Nothing was changed.
- *"Not saved: type the wording first."* The box was empty.
- *"English changed since correction"*: the English was rewritten after someone corrected this string. Their wording is still shown to Guests; check it still fits, then save it again (the flag clears).
- *"You can't change this wording."* or *"You don't have permission to do this."*: you don't hold Edit Translations (or, for legal wording, Edit Legal Translations). Ask the Super Admin.
- A whole language shows the English everywhere: tell the Super Admin; translation may not be set up yet (see the RUNBOOK).

## Ceremony Assets and links

**What it's for:** each Ceremony has its own invitation, designed outside the app: a card (a PDF or an image), sometimes extra images, and a short video. Upload them here so everyone sends the same, current files, and so each has a permanent address you can paste into a message.

**Who can do it:** anyone holding **Manage Invitations** (every Admin and the Super Admin) uploads. Inviters can see and copy; Coordinators see nothing.

**Allowed files:** PDF, JPEG, PNG or WebP for a Card or an Image, or a short MP4 for a Video, each **no bigger than 4 MB**. SVG, web pages and everything else are refused. **A longer video or a whole album doesn't go here**: put it online (a shared album or a video link) and add it as the Ceremony's **Photo Album** or **Live Stream** External Link, just below.

**Steps**

1. Tap **Ceremonies**, open the Ceremony and find **Assets & links**. (A Ceremony that is still *Date to be announced* works too: a "save the date" card can go first.)
2. Under **File**, tap and choose the file on your phone. The **Label** fills in from the file's name: change it to something clear ("Wedding card, Kannada"). Only staff see the label: Guests see *Invitation card*, *Picture* or *Video*, and the language you pick, in their own language. Check the **Kind**: Card, Image or Video, and the **Language** (or leave *Any language*).
3. Tap **Upload**. When the app has checked the file you'll see **Uploaded** and the asset appears in the list with a preview (a picture, a video player, or a link that opens the PDF in a new tab), its kind, size, who uploaded it and when.
4. To use it, tap **Copy address** on the asset and paste the address into a message.

**Guests see it too.** Every finished asset that isn't retired, and the Ceremony's External Links, appear on the Household Link and Guest Link pages of families invited to that Ceremony, at once. The one Shared by default for the page's language comes first.

**Read this first: assets are public.** Anyone who has an asset's address can open the file, without signing in. The address is long and can't be guessed, but once it is in a message it can be forwarded. **Never upload anything that holds a Guest's personal details**, such as a guest list, an ID or a phone number. The screen reminds you.

**If something goes wrong**

- *"That kind of file can't be used here"*: the app refused it before uploading. Export the file as a PDF, JPEG, PNG, WebP (or an MP4 video).
- *"That file is over 4 MB…"*: nothing was sent. Make the file smaller (export the image at a lower quality, or the PDF at screen size). For a video or an album, add an **External Link** instead.
- *"The upload didn't finish. Check your connection…"*: the file didn't arrive and nothing was kept. Try again on a better connection.
- *"The file's contents don't match its type"*: the file is not what its name says (for example a web page named `.jpg`, or an SVG renamed). Nothing is kept. Export a proper file and upload again.
- A finished asset can't be removed with **Remove**: **Retire** it. If a card must disappear for good (wrong date, wrong names), ask the Super Admin to delete its file.
- *"That file was deleted for good…"*: the Super Admin deleted that file. It can't be edited or restored; upload it again.
- *"Only a finished asset that isn't retired can be Shared by default"*: restore it, or wait for its upload to finish.

**Keeping assets right** (language, order, Shared by default, retire and restore)

Each asset has **Edit**, **Move up**, **Move down**, **Make Shared by default** and **Retire** buttons (you need **Manage Invitations**).

- **Language.** When you upload, or later under **Edit**, choose **English, Kannada, Tamil, Hindi** or **Any language**. A card in a language is offered to Households whose Preferred Language it is; an *Any language* card suits everyone. **Edit** also changes the **Label** and **Kind**. A Video stays an MP4, and a Card or Image can't become a Video.
- **Order.** **Move up** and **Move down** change where the asset sits in the list, and so where it is offered first.
- **Shared by default.** Tap **Make Shared by default** on the one asset for each language that the send screens should pre-select. Setting it on another asset in the same language and Ceremony takes the mark off the old one, and *Any language* counts as its own language. **Clear Shared by default** takes it off again. Only a finished, not retired asset can be Shared by default; changing an asset's language moves it out of the old language's default.
- **Replacing a card.** Upload the new card first (same language), tap **Make Shared by default** on it, then **Retire** the old one. New sends use the new card; messages already sent keep opening the old one, because a retired asset's address still works.
- **Retire and restore.** **Retire** hides an asset from every picker but keeps its address working, and moves it under **Retired**. **Restore** brings it back (it comes back without Shared by default). Retire is the normal way to take an asset away. You can't delete a file for good: only the Super Admin can, and only when a file must really disappear.
- **Uploaded before the latest schedule change.** When the Super Admin confirms a Schedule Change for a Ceremony (new date, time, venue or city), assets uploaded before it carry this flag. It is advice only: it blocks nothing. Upload the corrected card, retire the old one, then send the Ceremony Update.

### Photo album and live stream links

**What it's for:** each Ceremony has an **Assets & links** section. It holds the Ceremony's **External Links**: one **Photo album** link and one **Live stream** link (for example a Google Photos album and a YouTube or Zoom address), so anyone who asks "where's the stream?" gets one answer.

**Who can do it:** you (**Manage Invitations**) set, change and clear the links. Inviters see them read-only with a copy button; Coordinators don't see the section.

**Steps**

1. Tap **Ceremonies**, open the Ceremony, and find **Assets & links**.
2. Paste the full address (it must start with `https://`) into **Photo album link** or **Live stream link** and tap **Set**. A second address of the same kind replaces the first.
3. To take a link away, tap **Clear**. Changing a stream address on the day works the same way: paste the new one and tap **Set**.

The app never opens, previews or checks a link, and anyone who has an address can open it, so don't use one that must stay private.

**If something goes wrong:** *"Use a full address that starts with https://…"*: you pasted something else (a link starting `http://`, a bare name, or one over 2,000 characters); copy the address again from the album or stream's Share button. *Guests say the link doesn't open*: the app doesn't check links, so open the saved address yourself on a phone; if it fails, fix the sharing setting on the album or stream, or paste a new address.

