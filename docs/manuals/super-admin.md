# Super Admin manual

## Signing in and out

**What it's for:** getting into the app on your phone. There is no password.

**Who can do it:** anyone with an active account (the one Super Admin).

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

## Trying the app on staging

**What it's for:** practising with an invented wedding before real people use the app. Staging holds seed data only, never real people.

**Who can do it:** the Super Admin.

**Steps**

1. Open the staging site. Every page says TEST.
2. Sign in as one of the invented staff: two Admins, three Inviters, two Coordinators. Their emails are `+tag` versions of the family mailbox (for example `family+inviter-1@...`), so every code lands in that one inbox.
3. One invented Inviter is deactivated: signing in as them is refused, which is how you see deactivation.

**If something goes wrong**

- *No code arrives*: check the family mailbox and spam; the code is addressed to the `+tag` address you typed.
- *Your changes vanish*: each branch deploy resets staging to the same invented people, so nothing added there is kept.
