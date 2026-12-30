# Inviter manual

## Signing in and out

**What it's for:** getting into the app on your phone. There is no password.

**Who can do it:** anyone with an active account (Inviters).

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

**Who can do it:** anyone with an active account (Inviters), for their own devices.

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

**Who can do it:** anyone (Inviters). Nothing to download from an app store; it is the same app you use in the browser, with every screen.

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

**Who can do it:** any signed-in Inviter.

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

**Who can do it:** anyone the Super Admin gives a staging sign-in. The invented Inviters are Nikhil Fakename, Shruti Pretendia and Rohan Makebelieve; a fourth, Vikram Formerly, is deactivated and cannot sign in.

**Steps**

1. Open the staging site (every page says TEST) and sign in with a `+tag` email of the family mailbox, for example `family+inviter-1@...`. The code arrives in the family mailbox.
2. Everything you do is wiped at the next reset.

**If something goes wrong**

- *No code arrives*: check the family mailbox and spam, and ask the Super Admin.
- *The page says TEST*: that is staging, and it is meant to. Real people and the real wedding are on the site without that bar.
- *The code's subject starts with [TEST]*: staging marks every email that way, and it only ever mails the family mailbox, so nobody real is emailed.

## My access (what you can do in the app)

**What it's for:** to see your Role and every Permission you hold, in plain English, and where each one came from: **Your Role** (it comes with the Role), **Given to you** (the Super Admin or an Admin granted it) or **From a request** (it came from an approved request). The app hides screens and buttons you can't use; the server still refuses anything you try anyway.

**Who can do it:** every signed-in person, an Inviter. It only ever shows your own access.

**Steps**

1. Sign in and tap **My access** on the home screen.
2. Read the list under **What you can do**. A Permission for chosen hotels shows which ones.

**If something goes wrong**

- *A screen says "You don't have permission to do this"*: you opened a link (a bookmark, an old message) to something your access doesn't include. Tap **See what you can do**, and ask the Super Admin if you think you should have it.
- *A Permission you were given isn't listed*: it was withdrawn, or your Role changed. The list is read fresh every time you open it.


## Asking for Enter RSVPs

**What it's for:** Enter RSVPs lets you record who is coming, ages, children's details and Health Notes on a Household's behalf, for example for an elderly relative on the phone, and see its travel, stay and ride answers. You can't enter or change travel, stay or rides: ask the family to fill those in on their Household Link. You have it from the start. If the Super Admin has taken it away from the Inviter Role, you can ask for it with a short reason.

**Who can do it:** an Inviter, unless the Super Admin has changed who may ask. If you don't see the section below on My access, you can't ask.

**Steps**

1. Tap **My access** on the home screen and find **Enter RSVPs**.
2. Type why you need it, in a line, and tap **Ask for Enter RSVPs**. The status shows **Requested**.
3. Come back to My access later. **Approved** means you hold it now (it also appears under **What you can do**, marked *From a request*). **Declined** shows the Super Admin's note if they left one, and you may ask again.

**If something goes wrong**

- *"You already have a request waiting"*: one at a time; wait for the Super Admin.
- *"You can already enter RSVPs"*: you hold it already, from your Role or an earlier approval.
- *There is no Enter RSVPs section*: you're not on the list of people who may ask. Ask the Super Admin.
- *It was approved and later disappeared*: the Super Admin took it away. You may ask again, or ask them why.

## Households

The Households list is for Admins and the Super Admin. You put families forward with **Propose a Household** (below), and the Households accepted under you are in **My Circle** (below), where you can fix their Contacts.

## When a Household asks you to delete its details

**What it's for:** so a family's request reaches the one person who can act on it, the Super Admin.

**Who can do it:** anyone can pass it on. Only the Super Admin can record, close or carry out a request.

**Steps**

1. If they have their **Household Link**, ask them to open it and tap **Delete our details** at the bottom ([Guest manual](guest.md#asking-to-delete-your-details)). The Super Admin is emailed at once.
2. Otherwise tell the Super Admin the same day, by phone or in person, which Household asked and when. The Super Admin logs it.
3. Don't remove or edit the Household yourself as a way of doing it: **Remove Household** hides it and deletes nothing.

**If they change their mind:** they tap **Cancel request** on their link, or you tell the Super Admin.

## Proposing a Household

**What it's for:** to put a family you want invited in front of your reporting Admin. Nobody may invite on their own: your Admin accepts or rejects each proposal, and only an accepted Household can ever be sent anything.

**Who can do it:** you, an Admin and the Super Admin, with **Propose Households**. A Coordinator has no Propose button.

**Steps**
1. On Home, tap **My proposals**, then **Propose a Household**.
2. Type the family's name and at least one Contact: a phone number (any way you'd write it: it is saved as +91… by default) or an email address. As you type, the app tells you if someone already proposed that family ("Already proposed by Ravi on 12 Jan") or it is already invited ("Already invited (accepted under Lakshmi)"). You can still save: your proposal is joined with theirs for your Admin to see.
3. Choose the Default Side, Preferred Language and Preferred Channel, list the Guests you know of (one name per line) and add a short note for your Admin ("my college friend's family, they live in Pune", at most 500 characters).
4. Tap **Propose Household**.

**When a family is already proposed:** if the phone number or email address you typed is already on a proposal someone else made, your proposal is **merged** into theirs automatically (names and postal addresses never match). It counts against your Quota as well as theirs until your Admin accepts it; then it counts only against the person it was accepted under. In **My proposals** it shows "Merged: also proposed by …" and, when you open it, you see the other proposers' names, but only the phones, emails and Guests *you* added (a number you both typed shows for both of you). Your Admin sees everyone's. Proposing a family you already proposed yourself is refused ("already proposed"). If the number belongs to a family that is already **accepted**, your proposal is not merged: your Admin decides whether to join you to that Household or accept yours as a separate one. If joined, My proposals shows only **Accepted** and nothing counts against your Quota; you are not told which Household it was.

**If it goes wrong:** "A Contact is needed" means no phone or email was typed; "can take at most N Guests" is the Household Size Cap, so split the family or list fewer names; ages need Enter RSVPs, so leave them out.

## My proposals

**What it's for:** to see where each family you proposed stands. Each shows **Proposed**, **Accepted**, **Rejected** or **Withdrawn** and when it last changed. The screen says it plainly: nothing has been sent to these families yet. Tell no one to expect an Invitation before the proposal is accepted.

**Steps**
- Open a proposal that is still **Proposed** to remove or add a phone, email or Guest, or tap **Withdraw this proposal** if you put the family forward by mistake.
- A **Rejected** proposal shows your Admin's note, if they left one. You may propose the same family again later; your Admin will see the earlier Rejection.
- An **Accepted** proposal shows only that it was accepted. It is in hand.

**If it goes wrong:** "This proposal has already been decided or withdrawn" means your Admin acted first; refresh the list. A proposal you can't open is not yours or doesn't exist.

## Your Invitation Quota

**What it's for:** how many Households you may put forward. Your **Quota** is set by the Super Admin and counts Households, never people. **Used X of Y** counts the proposals of yours that are still **Proposed**, plus the Households accepted under you. A family you withdraw or that your Admin rejects stops counting at once, and a family accepted under someone else (or joined to one already accepted) doesn't count against you.

**Who can see it:** you, at the top of **My proposals** and **Propose a Household**. Nobody sees your count except you, your Admin and the Super Admin.

**Steps:** nothing to do; check "Used X of Y" before you propose. When it says no places are left, the **Propose Household** button is refused with *"This would take you over your Invitation Quota"*.

**If it goes wrong:** over your Quota, withdraw a proposal you no longer need (it frees its place at once) or ask the Super Admin to raise your Quota. If the Super Admin lowers your Quota below what you've already used, your Households stay and only new proposals are blocked.
## My Circle

**What it's for:** to see the Households you can help, and why each is in your Circle. A Household is there for one or more reasons: **Accepted under you** (an Admin accepted your proposal, or made you its Proposer), **Your own Household** (an Admin marked it as your own family, even though someone else proposed it) or **Added by an Admin** (an Admin put it in your Circle, for example a nephew you want to send to).

**Who can do it:** you, with **Fix Contacts** (an Inviter has it by default). Open it from **My Circle** on Home.

**Steps**
1. Tap **My Circle** on Home. Each Household shows its Side, how many Guests, and the reason it is there.
2. Tap one to open it. You see its name, Preferred Channel and Language, the Guests' names and Sides, and its Contacts. You never see bookings, costs, ID Proofs, ages, diet or staff notes.
3. A Household accepted, added or marked as your own a moment ago appears the next time you open My Circle. If an Admin removes one, or hands its Proposer role to someone else, it disappears just as quickly.

**If it goes wrong:** *"That Household isn't in your Circle"*: it isn't accepted under you (a proposal still waiting is not in your Circle yet), or the link is wrong. *"You don't have permission to do this"*: your access changed; tap **See what you can do** on Home.

## Correcting a Contact

**What it's for:** to fix a phone number, email or postal address of a Household in your Circle that was mistyped or has changed, so Invitations reach the family.

**Who can do it:** you, with **Fix Contacts**, for Households in your Circle only.

**Steps**
1. Open the Household from **My Circle**. Its **Contacts** are listed.
2. Tap **Correct** on a Contact, change it and tap **Save**. It changes for this Household only; another Household that had the old number keeps it. You can also change a phone's messaging apps and whose it is.
3. To add one, use **Add a Contact**. To stop using one, tap **Remove**, then **Yes, remove it from this Household**.
4. Every correction is recorded: who, when, the old value and the new one. Admins and the Super Admin can read that record on the Household. It is never written to the system logs.

**If it goes wrong:** the same messages as when proposing: *"Phone number isn't a phone number we can use"* means check the digits (a number outside India needs its `+` and country code); *"This Household already has that Contact"* means it is listed already. Nothing is saved when a message appears.

**Email skipped.** If a Household is labelled **Email skipped**, open it: the address is marked **Bouncing** (our email came back), **Marked as spam** or **Unsubscribed** (they stopped our invitation emails). Send their Invitation personally (below), and if it is bouncing, **Correct** the address once the family gives you the right one; the mark then clears.

## Health Notes

A **Health Note** tells the few people looking after a Guest on the wedding days (a Coordinator at a pickup, the hotel desk lead) that the Guest is Diabetic, has High BP or another condition, with a short note. It is health data, so it is kept apart from everything else, shown only to people the Super Admin trusts with it (**View Health Notes**), and every look is recorded.

### Recording a Health Note on a Guest's behalf

**What it's for:** a relative phones and tells you about a condition. Guests can add their own on their link (see the Guest manual); this is for those who don't use it.

**Who can do it:** anyone holding **Enter RSVPs**, for a Household they can see (Inviters: the Households in your Circle only).

**Steps**

1. Open the Household and find the Guest. Tap **Add or replace Health Note**. Every Guest shows this button, whether or not they already have a note, so the screen never gives anything away.
2. The **Health Note consent** appears first. **Read it to the Guest before they tell you anything about their health.**
3. Say who agreed: the Guest themself if they're an adult; for a child, pick the parent or other adult of the same Household who agreed for them. Tick that you read it and they agreed. The form opens only then.
4. Tick Diabetic, High BP and/or Other, and write a short note (up to 4,096 characters; Other needs a note). Practical words help most, e.g. "needs a snack by 11 if lunch runs late".
5. Tap **Save**. You see **Health Note saved** once. You won't see the note again, unless the Super Admin has given you View Health Notes.

To change a note, record it again: the new one replaces the old one, with a fresh consent.

**Don't** put conditions in the Guest's Staff Note or anywhere else: only here are they protected.

**If it goes wrong:** "The consent wording changed" means the screen is out of date: reload and read the new wording. "A child can't agree for themself" or "Choose an adult of this Household": pick the right person. If the Guest isn't found, the Household may be outside your Circle; ask an Admin.

### A child's details on the family's own link

On a Household Link or a grown-up's Guest Link, nothing optional about a child can be entered until an adult of that Household agrees there (**Give consent for …**, which is *guardian consent*). You don't do anything for it, and you can't give it for them on their link. If a family says they can't add a child's Health Note, ask them to tap **Give consent for …** first. If they take the consent back (**Your consents**), the child's birth date or age, Diet, Food and Access Needs and Health Note are deleted at once; the child stays on the list, still counted as a **Child** with no age, and the Household history says **Child's age, food and access needs deleted**. Don't type the details back in unless the family asks you to. Entering an age again sets their Age Group from it.

Recording on a child's behalf from your own screens is unchanged: you still pick the parent or other adult who agreed.

### Withdrawing a Health Note when a Guest asks

**What it's for:** a Guest can take their Health Note back at any time on their link, or they can ask you.

**Who can do it:** anyone holding **Enter RSVPs**, for a Household they can see.

**Steps:** open the Household, tap **Withdraw any Health Note** on the Guest, and confirm. Any note is deleted at once. You see the same "Done" message whether or not there was one, because nobody without View Health Notes may know whether a Guest had a note.

### What holders of View Health Notes see

People the Super Admin has given **View Health Notes** see a **Show Health Note** button on each Guest, and a **Health Notes** list on the home screen: the conditions, the note, who agreed and when, and who entered it on the Guest's behalf. A note a family added on its own link shows **Added on a Household or Guest Link** instead. Links never show what a note says, only that one is saved. As an Inviter you see only the Guests of your Circle. Every look is recorded, and the Super Admin reads the record. Everyone else sees no sign, icon or count anywhere that a Guest has a note.

## Seeing who's coming

**What it's for:** knowing who is coming to which Ceremony, who hasn't answered, and who told us.

**Who can do it:** anyone holding **Record Attendance** (Inviters have it from the start) or **Enter RSVPs**, for the Households in your Circle.

**Steps**

1. Tap **My Circle** on the home screen and open the Household.
2. Scroll to **RSVP**. Each Ceremony lists the Guests invited to it, each marked **Attending**, **Not attending** or **Not answered yet**. Someone left out of a Ceremony isn't listed under it.
3. Under each answer you see where it came from: the **Household Link**, a Guest's **Guest Link**, or the member of staff who recorded it, how they heard it and the date.

With only **Request Assistance** you see the stay, travel and ride sections below, but not who answered what about attendance.

**If something goes wrong:** *there is no RSVP section*: you hold none of these Permissions; ask the Super Admin. *"Nobody here is invited to a Ceremony yet"*: the Household has no Invitation, so there is nothing to answer.

## Seeing stay answers and requests

**What it's for:** knowing when each Guest arrives and leaves, who wants a stay arranged, and where that request stands.

**Who can do it:** anyone holding **Request Assistance** or **Enter RSVPs** (Inviters have Enter RSVPs from the start), for the Households in your Circle. With only **Record Attendance** you don't see this.

**Steps**

1. Open the Household and scroll to **RSVP**, then **Travel and stay** below the Ceremonies.
2. Each Guest shows their **Stay Window**, their **Stay Need** (Host-arranged, Self-arranged or Not needed, or not answered yet) and who answered.
3. A badge shows the Assistance Request: **Requested** (asked, waiting for a decision) or **Withdrawn** (no longer asked: they changed the answer, or are no longer coming). A request is not a booking; say so if the Household asks.

The Household gives these answers on its link; you can't enter or change them here yet.

**If something goes wrong:** *no Travel and stay section*: nobody has answered or is coming yet, or you don't hold the Permission. **Doesn't cover every day they are attending** under a Guest (attendance, an Invitation or a date changed after they answered): ask the Household to update the dates on its link.

## Reading Travel Needs and stale legs

**What it's for:** seeing which parts of each Guest's journey the families are asked to arrange.

**Who can do it:** anyone holding **Request Assistance** or **Enter RSVPs** (Inviters have Enter RSVPs from the start), for the Households in your Circle.

**Steps**

1. Open the Household and scroll to **RSVP**, then **Travel Legs** below **Travel and stay**.
2. Each Guest's journey is listed in order, leg by leg (from their **home city** through the Ceremony cities and back), with **Host-arranged**, **Self-arranged**, **Not needed** or **not answered yet**, and who answered.
3. **Requested** means they are waiting for a decision; **Withdrawn** means they no longer ask.
4. A leg marked **No longer part of their journey** (a *stale* leg) was answered before a Ceremony's date or city, or their attendance, changed. The Household no longer sees it. Its request is withdrawn the next time something about that Guest's RSVP is saved; until then don't act on it, and ask the Household to check the new legs on its link.
5. **Answered as … before it was split** means a Gateway now divides a leg they had answered; both parts carry that answer until the Household changes them.

**If something goes wrong:** *a journey has no legs from or to home*: the Household has no **Home city**. Ask your Admin to add it (or add it under **Edit Household** if you can) and the legs appear; ask the Household to answer them.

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

## Recording attendance from a phone call

**What it's for:** a Household tells you who is coming, by phone, face to face or in a message, and you enter it for them.

**Who can do it:** anyone holding **Record Attendance** or **Enter RSVPs**, for the Households in your Circle. This records attendance only: it shows and changes nothing about travel, stays, bookings or costs.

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

**RSVP summary** on the home screen gives the totals for your Circle: for each Ceremony how many are attending, not attending and yet to answer, then each Household with **All answered**, **Partly answered**, **Not answered** or **Not invited**. Tap one to open it.

## Sending an Invitation

**What it's for:** to send a Household its Invitation from your own email, WhatsApp, Signal or Telegram, with the message already written in its language.

**Who can do it:** anyone with **Send to Circle** (Inviters by default, for the Households in your Circle). A Household must be accepted and invited to at least one Ceremony, and have an email address or a phone number ticked for WhatsApp, Signal or Telegram. One adult can also be sent [their own link](#sending-one-guest-their-own-link).

**Steps**
1. Open **My Circle** and tap the Household. Scroll to **Invitation** and tap **Send Invitation**.
2. The message appears: the Household's name, its Ceremonies (or *Date to be announced*), its own Household Link and your name. It names no Guests. Choose another **Language of this message** if you like.
3. Check **Channel**. Only the ways this Household can be reached are listed, with their Preferred Channel chosen first. If there is more than one number or email address, pick one.
4. Tap the button for that Channel, then press **Send** in the app that opens. The send is recorded when you tap: the app can't know whether you pressed Send.
    - **Email:** **Open in my email app**. The address, subject and message are filled in.
    - **WhatsApp:** **Open in WhatsApp** opens their chat with the message typed in, on your phone or in WhatsApp Web on a computer.
    - **Telegram:** **Open in Telegram** shows Telegram's share screen with the message. You pick their chat; their number is shown above the message. The Household Link appears twice, which is harmless.
    - **Signal on a phone:** **Share to Signal** copies the message and opens your phone's share sheet. Pick Signal, then their chat. If only an empty chat opens, paste the message.
    - **Signal on a computer:** **Copy the message and open Signal** copies the message and opens Signal on their number. Paste it into the chat.

**The card**. The sheet shows which card goes; tap its name to look at it.
- **On a phone that can share files**, for WhatsApp, Signal and Telegram: **Share the card and message** opens your phone's share sheet with the card file and the message. Pick the app, then their chat, and press **Send**. The message is also copied: if only the card arrives, paste it.
- **On a computer, on a phone that can't share files, and for email**, the message carries a link to the card.
- To skip the share sheet and open their chat directly, tap **Send a link to the card instead**.
- **Send each Ceremony's card separately** (on the sheet, or under **Invitation** on the Household): for relatives who don't follow links, one card goes for each Ceremony they are invited to. It is remembered for the Household and shown in its history.
- **A shared card is recorded as soon as you tap Share**, before you pick an app. If you close the share sheet, tap **I didn't send it**.
- *"Couldn't attach the card":* the app has marked that try **Not sent** and the message now has a link instead; tap to send it.
- *"Couldn't get the card file":* the message has a link instead; tap to send it.

### When a Household is done

Nobody gets a second Invitation unless you choose to send again.
- **The Household's own message sent** (the Household Link): done.
- **Only people's own links sent** (the **Send to** buttons, or Bulk email): **Some sent** while an invited adult with their own email address or messaging number hasn't had theirs, or a family address or number (**Whose is it?** left as the Household's) hasn't been written to. Children, adults with no contact of their own and bouncing addresses don't hold it open. Sending once to either a person's email or phone reaches them. While every email of theirs is still waiting to go (Bulk), it reads **Queued** instead; it stays in the not-yet-sent runs if someone is left.
- So if you only know the main person's contact, one message and you are done.
- While it is **Some sent**, **Send Invitation** offers only those not yet reached, one at a time; tap a name under **Also still to send** to choose another. Sending to the family's own address does the whole Household, so send people their own first. To send the whole Household its message again anyway, tap **Send again to the whole Household instead**.
- *"That has been sent since":* someone else sent it while your screen was open. Close and open it again.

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

**What it's for:** to send many Invitations in one sitting, one Household after another, one tap each.

**Who can do it:** anyone with **Send to Circle**, for the Households they can reach (Inviters: their Circle).

**Start one**
1. Open **My Circle** and tap **Start a Send Run**.
2. A run takes the Households not sent yet, and those with someone still to send (**Some sent**). **Channel** can narrow it to one (say a WhatsApp evening): Households that prefer it, and those with no usable preference who can be reached that way. **Also resend to those already sent** adds the others, for instance after a link problem.
3. Tap **Start the Send Run**.

**Walking it**
- You see one Household, its Channel, number or address and message, and "1 of 40". Tap the button, press **Send** in your app, then come back: the run has moved to the next Household. If it hasn't, tap **Next**.
- **I didn't send it** takes the last send back, and the run shows that Household again.
- **Write the message:** a Household with a working link is not given a new one until you tap this, because the old link then stops working. **Skip** leaves it alone.
- **Some sent** Households: only the people and family addresses not yet reached are offered, one message each. After you send one, the same Household shows the next; **Skip** leaves the rest of it for another run.
- **Skip** leaves a Household out of this run (to phone them, say). They are still not sent, so your next run has them again.
- **Pause** keeps your place. **Resume** it later, on this phone or any other you sign in on. **Finish** ends the run.
- You have one run open at a time.
- *"This Send Run is finished":* it was finished, for instance on your other device. Nothing is lost; tap **Start another run**.

**The end of the run** lists **Can't be messaged** (give those by Hand Delivery or Post/Courier, or add a Contact; a Household not invited to any Ceremony is listed too, and needs an Admin) and **Skipped**.

**If it goes wrong**
- *"Just sent by …":* someone else sent to that Household since you started, so it left your run.
- A Household that leaves your Circle leaves the run too.
- *"No Household matches":* nothing fits your choices; everyone may have been sent already.
- *"Not recorded yet" / "Couldn't reach the run":* you are offline. The send is kept on your phone and recorded when you're back online; then the run moves on.

## Sending one Guest their own link

**What it's for:** to send one adult in a Household their own Invitation, for example someone who has only a phone, or whose Bulk email bounced. It greets them by name, lists only their Ceremonies and carries their own **Guest Link**. The introduction, subject and closing line are the ones staff wrote under **Invitation Message**; the greeting and link lines are the personal ones.

**Who can do it:** anyone with **Send to Circle** (Inviters by default, for the Households in your Circle). The person must be an adult, invited to at least one Ceremony, with an email address or a phone marked for WhatsApp, Signal or Telegram that is **their own** (**Whose is it?** under Contacts). A child has no link of their own.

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
1. **My Circle** shows each Household's **Invitation status**: **Not sent**, **Some sent** (see [when a Household is done](#when-a-household-is-done)), **Sent (Personal, not confirmable)**, and, when an Admin emails your Households in bulk, **Queued** (waiting to go), **Sent**, **Delivered** or **Bounced or complained · send personally** (a cancelled or failed email counts as not sent; one person's bounced email doesn't show the Household as bounced if another of its Invitations got through). Delivered and Bounced come only when the wedding domain sends; from a Gmail account a Bulk email stays **Sent**, so you won't know if it arrived. Tick **Only those still to send the Invitation** to see who is left.
2. Open a Household for its **Dispatch history**: who sent it, when, by what Channel, in which language and for which Ceremonies, and which Guest it was for. A **Bulk** entry is an email sent from the wedding's Sending Account: **Queued**, **Handed over**, **Failed** or **Cancelled**. **Who gets which link:** an adult Guest's own email address (**Whose is it?** under Contacts) gets a personal Invitation with their own Guest Link and only their Ceremonies; any other address of the Household gets the Household Link. So it is worth recording whose each address is. A Bulk email makes a new link of the kind it carries, so an earlier Household Link (or that Guest's earlier Guest Link) stops working. If you send yours after the Admin's **Send** and before their email has gone, theirs is **Cancelled: a newer Household Link had been made** and yours keeps working.

**If it goes wrong:** someone else's send can be marked **Not sent** only by them or by an Admin with **Manage Invitations**. A Household that isn't in your reach won't open.

## Seeing your Circle's Invitations

**What the Household sees:** its Household Link shows its own name, its Guests with their Age Group, and only the Ceremonies each is invited to, with day, time, venue and city; never Staff Notes, Contacts, costs or another Household.

**What it's for:** a family calls and asks "are we invited to the Haldi?". You can answer on the spot.

**Who can do it:** anyone with **Send to Circle** (Inviters by default), for the Households in your Circle only.

**Steps**
1. Open **My Circle** and tap the Household.
2. **Invitations** lists every Ceremony (including ones still *Date to be announced*) marked **Invited** or **Not invited**, and how many of the family's Guests that covers.
3. Under a Ceremony, **Left out** names anyone not asked to it (for example the men of a family for a women-only Haldi), and **Invited alone** names anyone asked without the rest of the family. Don't promise those people a place.

**If it goes wrong:** you can't change Invitations: only an Admin can. If something is wrong, ask your Reporting Admin. A Household that isn't in your Circle won't open.

## Imported Households

**What it's for:** an Admin may load a family's guest list from a spreadsheet instead of you typing it (see the Admin manual, "Importing a guest list"). The sheet names a proposer for each Household by staff email. Where it names you, the Household is yours as if you had proposed it yourself.

**Who can do it:** you have no Import screen unless the Super Admin grants you Import Households. You only read and look after the result.

**Steps**

1. Open **My proposals**. Imported Households that name you are listed there: *Proposed* while they wait for your Reporting Admin, or already accepted if the Admin marked them so in the sheet. Accepted ones are also in **My Circle**.
2. Check them like your own. While one is still Proposed you can edit or withdraw it as usual.
3. Each one takes a place in your **Invitation Quota**. The import refuses any Household that would take you over it.
4. If you and somebody else proposed the same family (the same phone or email), the two are merged into one, as always, and you see it as merged.

**If it goes wrong:** a Household you didn't ask for: withdraw it while it is Proposed, or tell your Reporting Admin once it is accepted. One you expected is missing: ask the Admin who uploaded the sheet, since it may name another proposer or have been over your Quota. You never see Households imported for somebody else.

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

## My Quota

**What it's for:** how many Households you may put forward (propose), set by the Super Admin. A Quota counts Households, not people.

**Who can see it:** you, on your own My access screen. Nobody but the Super Admin sees anyone else's Quota, and you never see another person's.

**Steps:** tap **My access** on the home screen. **My Quota** says how many Households you may put forward and whether it's *your Role's Default Quota* or *set for you by the Super Admin*.

**If something goes wrong:** *the number went down*: the Super Admin changed it. Nothing you already proposed is removed; you just can't propose more beyond it. *It says 0*: you may not propose for now; ask the Super Admin.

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

## Ceremony Assets and links

**What it's for:** each Ceremony has its own invitation card, sometimes extra images, and a short video, uploaded by the Admins. You can see them, check what a Household will receive and copy an asset's address into a message.

**Who can do it:** you can see and copy, with **Send to Circle**. Only Admins (Manage Invitations) upload, edit, retire or restore; only the Super Admin deletes a file.

**Steps**

1. Tap **Ceremonies**, open the Ceremony and find **Assets & links**.
2. Look at each asset's preview: a picture, a video you can play, or a PDF that opens in a new tab. Its kind, size, who uploaded it and when are shown.
3. Tap **Copy address** to copy its permanent address, then paste it into your message.
4. You see the **current** assets only. An asset an Admin has **retired** (replaced by a newer card) is not offered to you, although messages already sent with its address still open. Each asset shows its **language** (Kannada, Tamil, Hindi, English or Any language); the one marked **Shared by default** is the card the send screens pre-select for that language. If an asset says **Uploaded before the latest schedule change**, ask an Admin whether a corrected card is coming before you send it.

**Read this first: assets are public.** Anyone with an address can open the file without signing in. Send an address only to the people it is meant for, and never add a Guest's personal details to anything you share.

**If something goes wrong:** *no Assets & links section or no assets*: an Admin hasn't uploaded one yet, ask them. *An asset says "Not finished" or "Failed"*: an old upload that never completed; it is not usable, tell an Admin. *The address doesn't open*: check you pasted all of it; if it still fails, tell an Admin.

### Photo album and live stream links

**What it's for:** when a relative asks "where's the photo album?" or "where can I watch the stream?", open the Ceremony and read its **External Links**.

**Who can do it:** you can see them (**Send to Circle**) but not change them; an Admin sets them. Coordinators don't see this section.

**Steps:** tap **Ceremonies**, open the Ceremony, and look under **Assets & links** for **Photo album** and **Live stream**. Tap **Copy** to copy an address, then paste it into your message. If a link isn't there yet it says *No … link has been added*.

**If something goes wrong:** *a link is missing or doesn't open*: tell an Admin; they can change it at any time.

