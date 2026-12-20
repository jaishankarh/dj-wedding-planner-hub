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

**What it's for:** answering "when is it, and where?" without asking. Every Ceremony is listed with its Kind, date and start time (or **Date to be announced**), venue (or *Venue to be announced*) and city, in date order with the ones still to be announced after them. **C**, the first Ceremony's date, is at the top.

**Who can see it:** every staff person, read-only. If the Super Admin grants you **Manage Setup**, you also get **Setup** on your home screen, where you can add Ceremonies and change their name and Kind (see the Super Admin manual's *Setup Panel and Ceremonies*).

**Steps:** tap **Ceremonies** on the home screen; tap a Ceremony to see its schedule.

**If something goes wrong:** *a date or venue looks wrong*: only the Super Admin sets them; propose a Schedule Change (below). *A Ceremony is missing*: ask whoever holds Manage Setup to add it.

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
2. Find the string: choose a **Language** and a **State** (for example *Machine translated*, or *English changed since correction*), or type words from the English or the translation in **Search**. Each card says where the words appear (for example "Button under each Ceremony on the Household Link"), so you translate them in the right sense.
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

**Allowed files:** PDF, JPEG, PNG or WebP up to **15 MB** for a Card or an Image; MP4 up to **50 MB** for a Video. SVG, web pages and everything else are refused.

**Steps**

1. Tap **Ceremonies**, open the Ceremony and find **Assets & links**. (A Ceremony that is still *Date to be announced* works too: a "save the date" card can go first.)
2. Under **File**, tap and choose the file on your phone. The **Label** fills in from the file's name: change it to something staff will recognise ("Wedding card, Kannada"). Check the **Kind**: Card, Image or Video, and the **Language** (or leave *Any language*).
3. Tap **Upload**. A progress bar shows while it goes. When it finishes and the app has checked the file you'll see **Uploaded** and the asset appears in the list with a preview (a picture, a video player, or a link that opens the PDF in a new tab), its kind, size, who uploaded it and when.
4. To use it, tap **Copy address** on the asset and paste the address into a message.

**Read this first: assets are public.** Anyone who has an asset's address can open the file, without signing in. The address is long and can't be guessed, but once it is in a message it can be forwarded. **Never upload anything that holds a Guest's personal details**, such as a guest list, an ID or a phone number. The screen reminds you.

**If something goes wrong**

- *"That kind of file can't be used here"* or *"That file is too big"*: the app refused it before uploading. Export the file as a PDF, JPEG, PNG, WebP (or an MP4 video) within the size limits.
- *"The upload didn't finish. Check your connection…"*: the file didn't arrive. The unfinished upload is listed under the form as *Not finished*: tap **Remove**, then try again on a better connection.
- *"Failed: the file's contents don't match its type, so it was removed"*: the file is not what its name says (for example a web page named `.jpg`, or an SVG renamed). Nothing is kept. Export a proper file and upload again; tap **Remove** to clear the *Failed* row.
- *"Failed: the file that arrived is not the size you chose"*: the upload was cut or changed on the way. Remove it and upload again.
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

