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

**What it's for:** Enter RSVPs lets you fill in a whole RSVP on a Household's behalf, for example for an elderly relative on the phone. You don't have it automatically; you ask the Super Admin, with a short reason.

**Who can do it:** an Admin, unless the Super Admin has changed who may ask. If you don't see the section below on My access, you can't ask.

**Steps**

1. Tap **My access** on the home screen and find **Enter RSVPs**.
2. Type why you need it, in a line, and tap **Ask for Enter RSVPs**. The status shows **Requested**.
3. Come back to My access later. **Approved** means you can enter RSVPs now (it also appears under **What you can do**, marked *From a request*). **Declined** shows the Super Admin's note if they left one, and you may ask again.

**If something goes wrong**

- *"You already have a request waiting"*: one at a time; wait for the Super Admin.
- *"You can already enter RSVPs"*: you hold it already, from your Role or an earlier approval.
- *There is no Enter RSVPs section*: you're not on the list of people who may ask. Ask the Super Admin.
- *It was approved and later disappeared*: the Super Admin took it away. You may ask again, or ask them why.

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

7. To remove a Household added by mistake, tap **Remove Household** at the bottom, then **Yes, remove …**. It disappears from the list and can no longer be changed; its history is kept. There is no undo in the app: ask the Super Admin if it was the wrong one.
8. **Home location** (optional) pins where the Household lives, for travel and cab pickups later. In Google Maps, find the home and drop a pin on it (press and hold), then copy the long link from the browser's address bar (it starts `https://www.google.com/maps/…`) or the coordinates Maps shows (e.g. `12.9716, 77.5946`), and paste it into **Home location** when adding the Household or under **Edit Household**. The app reads the pin from what you paste; it never opens the link or asks Google anything. The Household then shows **Open in Maps ↗** under Home location, which opens that spot in Maps. To remove it, empty the field under **Edit Household** and save. Like an address, a Home location is seen only by people with Manage Households and is never written to the app's logs.

Every change is kept in the Household's **Household history**: who changed what, from what to what, how and when. Tap **Household history** at the bottom of a Household to read it, newest first ("From the family's list" by "Seed data" marks entries made before anyone signed in).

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
5. **Staff Note** (at most 200 characters): practical arrangements only, e.g. "travels with a helper" or "prefers lower berth". **Never write a diagnosis or medical condition here**: those belong in a Health Note, which comes later with its own consent and tighter access.
6. Say **How was this given?** (typed in by you, by phone, in person, or from the family's list) and tap **Save**. The Guest's "Last entered by" line and the Household history now show you, how and when.
7. You can also fill these in when adding a Guest, in **Add a Guest**.

### Removing a Guest

**What it's for:** to take out a Guest added by mistake (a duplicate, a wrong name) so they no longer count towards anything.

**Who can do it:** anyone with **Manage Households**.

**Steps**

1. Tap **Edit** under the Guest, then **Remove Guest**, then **Yes, remove <name>**.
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

## Importing a guest list

**What it's for:** to load a family's guest list from a spreadsheet instead of typing hundreds of Guests one at a time. You upload a file, read a **preview** of exactly what would be created, and only then press **Apply**. Nothing is saved before that.

**Who can do it:** you, an Admin, and the Super Admin, with **Import Households**. Inviters and Coordinators don't see **Import a guest list**; if the Super Admin has granted it to one of them they do.

**Steps**

1. On **Households** tap **Import a guest list**, then **Download the template**. Open it in your spreadsheet. The template's first row holds the headings: `Household name`, `Guest name`, `Side`, `phone`, `email`, then the optional `phone 2`, `phone 3`, `email 2`, `address`, `city`, `postal code`, `country`, `preferred channel`, `preferred language`, `diet`, `food needs`, `access needs`, `birth date`, `age`; a family's own sheet with other headings works too (step 3).
2. Fill it in with **one row per Guest**. Rows with the same Household name become one Household (capitals and extra spaces don't matter). **Side** is `bride` or `groom` (also "Bride's side" and the like); the Household's default Side is the first Side given in its rows. Put a phone number or email on any row of the Household: the same number typed twice is one Contact. Phones can be typed any way (`98450 12345`, `+91-9845012345`, `09845012345`); a number abroad needs its `+` country code. Up to three phones and two emails a row. Household-level columns (`preferred channel`, `preferred language`, the address) can be filled on any one row of the Household; if two rows of one Household disagree it is an error. Per-Guest columns: `diet` (veg, non veg, jain), `food needs` (no sugar, low salt, satvik, vegan), `access needs` (wheelchair, no stairs, walking help), several in one cell separated by commas, usual spellings accepted ("vegetarian", "sugar free", "ground floor"…). Give a `birth date` (`15/03/2010` or `2010-03-15`) or an `age` in whole years, not both: the preview shows the Age Group (Infant, Child, Teen, Adult) that follows. Only someone holding **Enter RSVPs** can import birth dates or ages. Blank cells take the usual defaults (no Diet, English, no Preferred Channel).
3. Back on **Import a guest list** choose the file: an Excel workbook (`.xlsx`) as it is, or a CSV saved as **UTF-8** (commas or semicolons). Up to 5,000 rows, 60 columns and 4 MB (a bigger file is refused before it is sent; save fewer columns or split the sheet); the first row of the sheet must be its headings. Excel's cached values are read: a formula shows what Excel last calculated, and a formula Excel never calculated is blank. Dates come in as dates. Macro-enabled (`.xlsm`), old `.xls` and password-protected files are refused: save a plain `.xlsx` without a password.
   - **Several sheets:** the app asks **Which sheet?** (hidden sheets are marked). Import one sheet at a time; upload the file again for the next.
   - **What is in each column?** The app guesses from English headings ("Family", "Name", "Mobile", "E-mail", "Side of family", …) and shows an example from each column. Change any column with its menu, or leave it on **Ignore**. A field has one column, and **Household name** and **Guest name** are needed before **Show the preview** works. Columns left on Ignore are dropped and never saved. Your choices are remembered for sheets with exactly the same headings, so uploading the master sheet again needs one tap. A sheet in the template's own headings skips this step. The app keeps no copy of your file: your phone or computer sends it again when you tap **Show the preview**, so don't change or replace the file in between (the app refuses a different file with "That isn't the file you uploaded a moment ago").
4. Read the preview. The summary says how many Households will be created and how many Guests are in them. **Households with errors come first**, each saying the sheet row and what is wrong ("Row 14: Phone isn't a valid phone number"). Use **All**, **Error**, **Create**, **Update** or **Skip** (each with its count) to filter. A phone or email two Households in the file share is shown as an amber warning, not an error: check it is meant (one family's number on two Households, say), then Apply as usual. A Household with any error is left out as a whole; the others are still applied.
5. Tap **Apply** to create the Households (all or none: if anything fails nothing is saved), or **Cancel** to throw the preview away. A preview you leave alone is deleted after 24 hours.

**If it goes wrong**

- A Household in error: fix the row in your sheet and upload it again. An error never half-creates a Household.
- A Household over the **Household Size Cap** is an error too ("has more Guests than the Household Size Cap allows").
- "Nothing was saved because a Household couldn't be added": something changed since the preview (for example the Size Cap was lowered). Upload the file again.
- "This preview has expired or was already used": upload the file again.
- Uploading the same sheet twice is safe: the second preview shows every Household as **Skip** (see *Re-uploading an updated sheet*).
- "The guest list changed after this preview was made": press **Preview again**, check the new preview and then Apply.
- A file is refused with its reason: "has macros" (save as `.xlsx`), "old Excel file" (save as `.xlsx`), "password-protected or encrypted" (remove the password and save again), "far bigger than it looks once opened" (a corrupt or hostile file), "more than 5,000 rows" or "more than 60 columns" (split the sheet), "over 4 MB".
- "Still needed: Household name and Guest name": point a column at each before the preview can be shown.
- Health notes in a family sheet are never read: there is no health field to map to, a column headed "Health" or "Medical" is never guessed (leave it on Ignore), and every column left on Ignore is dropped and never stored. The file itself is never kept, and neither is any column you left on Ignore: the app holds only the columns you matched, until you Apply or Cancel (or 24 hours pass).

Imported Households show in each one's **Household history** as "From the family's list".

### Re-uploading an updated sheet

**What it's for:** the family keeps one master sheet and fixes it as things change (a new phone number, a newborn, a changed Diet). Upload the whole sheet again; the app finds the Households already in the app and **updates** them. It never makes copies and never deletes anyone.

**Who can do it:** the same people as importing (**Import Households**).

**How a row is matched**

- A group of rows (the rows with one Household name) is the Household already in the app when it has the **same name** (capitals and extra spaces don't matter) **and at least one Contact in common** (the same phone number, email address or postal address). A sheet cannot rename a Household: rename it in the app first. The same name with no Contact in common is a different family, so it is a new Household, and the preview warns "A Household with this name already exists but shares no phone or email" so you can check it isn't the same family.
- **If a Household's only Contact changed in your sheet** (a new phone and no old phone, email or address left on any of its rows), the app can't tell it is the same Household, so it previews as a **Create** with that warning and Apply would make a duplicate. Fix it before you Apply: keep one old Contact on the family's rows for this upload (the new phone is added beside it), or change the Contact in the app first and then upload.
- Only Households you can change in the app (your **reach** for Manage Households: every accepted Household for an Admin) are matched. A **Proposed** Household still waiting in an Acceptance Queue is not: a sheet row with its name and phone comes in as a new, accepted Household beside it, so accept or reject waiting proposals first. Merging into a Proposed Household comes with the proposer column (#146).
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
| *Guest name repeats a Guest already in this Household* | The same Guest twice in one Household. Delete one row. |
| *has more Guests than the Household Size Cap allows* | Split the Household or ask the Super Admin about the cap. |

The amber **warnings** *Phone/Email is also used by another Household in this file* and *A Household with this name already exists but shares no phone or email* never stop an import: check they are meant, then Apply as usual.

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
