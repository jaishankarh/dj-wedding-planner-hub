# Coordinator manual

## Signing in and out

**What it's for:** getting into the app on your phone. There is no password.

**Who can do it:** anyone with an active account (Coordinators).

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

**Who can do it:** anyone with an active account (Coordinators), for their own devices.

**Steps**

1. Open the home screen. **My devices** lists each device as a plain label (for example "Chrome on Android"), when you signed in and when it was last used. The one in your hand says **This device**.
2. If you see one you don't recognise, or you lost a phone, tap **Sign out other devices**. Every other device is signed out on its very next tap; this one stays signed in. Tap **Sign out** to sign out of this device too.
3. To get back in on a new device, sign in with a new code as usual.

"Last used" is rounded to about 15 minutes.

**If something goes wrong**

- *You can't open the app on any device, or no device is in your hand*: ask the Super Admin or a Tech Deputy to sign you out of everywhere (a command they run); then sign in again with a new code.
- *The list shows a device you don't know even after signing out others*: someone else may have your email. Tell the Super Admin.

## Installing the app

**What it's for:** putting the app on your phone's home screen, so it opens like an app, full screen, with the wedding's name and icon, and opens even with no signal. Coordinators need it most: on the wedding days you'll work on platforms, in arrival halls and basements with no signal. (Recording pickups and check-ins without signal arrives with the Ops Events screens.)

**Who can do it:** anyone (Coordinators). Nothing to download from an app store; it is the same app you use in the browser, with every screen.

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

**Who can do it:** any signed-in Coordinator.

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

**Who can do it:** anyone the Super Admin gives a staging sign-in. The invented Coordinators are Divya Samplekar and Karthik Mockwal.

**Steps**

1. Open the staging site (every page says TEST) and sign in with a `+tag` email of the family mailbox, for example `family+coordinator-1@...`. The code arrives in the family mailbox.
2. Everything you do is wiped at the next reset.

**If something goes wrong**

- *No code arrives*: check the family mailbox and spam, and ask the Super Admin.
- *The page says TEST*: that is staging, and it is meant to. Real people and the real wedding are on the site without that bar.
- *The code's subject starts with [TEST]*: staging marks every email that way, and it only ever mails the family mailbox, so nobody real is emailed.

## My access (what you can do in the app)

**What it's for:** to see your Role and every Permission you hold, in plain English, and where each one came from: **Your Role** (it comes with the Role), **Given to you** (the Super Admin or an Admin granted it) or **From a request** (it came from an approved request). The app hides screens and buttons you can't use; the server still refuses anything you try anyway.

**Who can do it:** every signed-in person, a Coordinator. It only ever shows your own access.

**Steps**

1. Sign in and tap **My access** on the home screen.
2. Read the list under **What you can do**. A Permission for chosen hotels shows which ones.

**If something goes wrong**

- *A screen says "You don't have permission to do this"*: you opened a link (a bookmark, an old message) to something your access doesn't include. Tap **See what you can do**, and ask the Super Admin if you think you should have it.
- *A Permission you were given isn't listed*: it was withdrawn, or your Role changed. The list is read fresh every time you open it.

## Households

The Households screens are for Admins and the Super Admin. You'll see the Guests you look after through your Posts in a later update (Spec 8.1). If a family's details need fixing now, tell your Admin.

## Showing a Health Note

**What it's for:** a Health Note tells you a Guest is Diabetic, has High BP or another condition, so you can look out for them if a pickup runs late or a meal is delayed.

**Who can do it:** only people the Super Admin has given **View Health Notes** (and, for now, Reach every Household). Without it you see no sign that a Guest has a note.

**Steps**

1. Before a Ceremony day, open **Health Notes** from the home screen: the list of everyone with a note, with Guest, Household, conditions and note, who agreed and when, and who entered it on the Guest's behalf.
2. Where you can open a Household's page, each Guest also has a **Show Health Note** button that shows just that Guest's note (or says there is none). Your day view for your Posts will show them too, later.

**Every view is recorded**: each tap, and each note in the list, with your name and the time. The Super Admin reads that record. Open notes only when you need them, and never copy one into a message, a spreadsheet or a WhatsApp group.

**If it goes wrong:** "You don't have permission" means you don't hold View Health Notes (or it was taken back); ask the Super Admin.

## The Triage Inbox (replies by email)

**What it's for:** relatives often answer the invitation email in their own words. Those emails (**Replies**) collect in the **Triage Inbox**, and you can help read them in the busy weeks.

**Who can do it:** Coordinators hold **Handle Replies** by default.

**Steps**

1. On Home, tap **Triage Inbox**. Unread Replies come first; the buttons along the top filter the list.
2. Tap a Reply to read it. It shows the family's Household name, Side and Inviter when the sender is known.
3. You usually can't open the Household itself. Tell an Admin what the Reply says (or forward them the Reply), and mark it **Resolved** once it's handled.

The sender may already have had an automatic answer with the Help Number (and, if known, their Household Link); it doesn't replace reading the Reply. A yellow note at the top of the Inbox means a Gmail account is in use: new replies go to that Gmail inbox and no automatic answer is sent.

**If something goes wrong**

- *"This Household isn't one you can open"*: that's expected for Coordinators; hand it to an Admin.
- *You don't see Triage Inbox on Home*: the Super Admin may have taken Handle Replies away from Coordinators; ask them.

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

## Ceremonies (the programme)

**What it's for:** answering "when is it, and where?" without asking. Every Ceremony is listed with its Kind, date and start time (or **Date to be announced**), venue (or *Venue to be announced*) and city, in date order with the ones still to be announced after them. **C**, the first Ceremony's date, is at the top (or *Date to be announced* while no Ceremony has one), with how many Ceremonies still have no date. C is the earliest date among the Ceremonies that have one: a Ceremony still to be announced doesn't hold it back. Age Groups are worked out as of C, so they follow it when the Super Admin confirms a date.

**Who can see it:** every staff person, read-only. If the Super Admin grants you **Manage Setup**, you also get **Setup** on your home screen, where you can add Ceremonies and change their name and Kind.

**Steps:** tap **Ceremonies** on the home screen; tap a Ceremony to see its schedule.

**If something goes wrong:** *a date or venue looks wrong*: only the Super Admin sets them, through a Schedule Change; tell an Admin or the Super Admin. *A Ceremony is missing*: ask whoever holds Manage Setup to add it.

**Proposing a Schedule Change:** if the Super Admin gave you **Manage Setup**, you can also propose a new date, start time, venue or city for a Ceremony: open it, tap **Propose a Schedule Change**, change what's new, give a reason and tap **Propose**. The Super Admin confirms it before anything changes; **Schedule Changes** on your home screen shows its status. Without Manage Setup, tell an Admin instead.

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
