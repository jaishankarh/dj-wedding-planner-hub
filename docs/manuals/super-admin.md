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

## Your devices

**What it's for:** seeing where you're signed in, and signing out of a phone you've lost or no longer trust.

**Who can do it:** anyone with an active account (the Super Admin), for their own devices.

**Steps**

1. Open the home screen. **My devices** lists each device as a plain label (for example "Chrome on Android"), when you signed in and when it was last used. The one in your hand says **This device**.
2. If you see one you don't recognise, or you lost a phone, tap **Sign out other devices**. Every other device is signed out on its very next tap; this one stays signed in. Tap **Sign out** to sign out of this device too.
3. To get back in on a new device, sign in with a new code as usual.

"Last used" is rounded to about 15 minutes.

**If something goes wrong**

- *You can't open the app on any device, or no device is in your hand*: ask the Super Admin or a Tech Deputy to sign you out of everywhere (a command they run); then sign in again with a new code.
- *The list shows a device you don't know even after signing out others*: someone else may have your email. Tell the Super Admin.

## Adding an Admin

**What it's for:** giving a family member their own account, so they can start working without you creating anything elsewhere.

**Who can do it:** only you (the Super Admin).

**Steps**

1. On the home screen tap **People**. You see everyone on the staff, their Role, and who is deactivated.
2. Under **Add a person**, type their name and email, choose **Admin** as the Role, and tap **Add person**. Capitals in the email don't matter.
3. They get a welcome email saying to open the app and sign in with an email code. They sign in exactly as you do (see *Signing in and out*).

Choose the Role in the form (see *Managing people* for Inviters and Coordinators). Nobody can be made a Super Admin: your account comes from the deployment settings and there is only ever one.

**If something goes wrong**

- *"Someone already has that email address"*: that person is already on the staff (a deactivated person counts). Use the other address.
- *"Check the name and the email address"*: the name is blank or the email isn't an address.
- *They say no welcome email arrived*: check spam, then ask them to try signing in anyway; the code email is the same route. If the screen said the welcome email couldn't be sent, tell a Tech Deputy.
- *"You don't have permission to do this"*: your sign-in has ended or you opened People on another account. Sign in as the Super Admin.

## Managing people

**What it's for:** adding Inviters and Coordinators, changing someone's Role or the Admin an Inviter reports to, and switching a person off or on again.

**Who can do it:** only you (the Super Admin).

**Steps**

1. Open **People**. To add someone, fill in **Add a person**, choose **Inviter** or **Coordinator**, and for an Inviter choose their **Reporting Admin** (an active Admin). Tap **Add person**.
2. To change someone, tap **Edit <name>**, pick the new Role (and the Reporting Admin for an Inviter) and tap **Save**. Changing a Role signs them out on every device; they sign in again with a new Role. Anything you gave them individually stays.
3. To switch someone off, tap **Deactivate <name>**: they are signed out everywhere at once and can't sign in. Their name stays on everything they did. **Reactivate** brings them back.

You can't change or deactivate the Super Admin (you), make a second Super Admin, or delete anyone.

**If something goes wrong**

- *"An Inviter needs an active Admin to report to"*: choose an Admin who isn't deactivated.
- *"This Admin still has Inviters"*: edit each of their Inviters and pick another Admin, then try again.
- *"Their Admin is deactivated"* when reactivating an Inviter: reactivate the Admin first, or edit the Inviter and pick another Admin.

## Reading the manuals

**What it's for:** reading these manuals on the docs site.

**Who can do it:** anyone signed in as the Super Admin.

**Steps**

1. Open the docs link you were given. If you aren't signed in to the app, you are taken to sign in (email, then the 6-digit code) and then straight back to the page you wanted. You never sign in a second time.
2. You land on the manuals. You also see the developer docs, runbook and decision records, which no other Role sees until you give them **View Developer Docs**.
3. The docs remember you for 15 minutes at a time and renew themselves quietly while you are signed in.

**If something goes wrong**

- *You keep going round to the sign-in page*: tap **Sign out** on the app's home screen, sign in again and open the docs link once more. If it still loops, ask a Tech Deputy: the fault is on the server side (the docs and the app disagree about the signing key).
- *"This part of the docs isn't open to you"*: you tried a page outside the manuals. As the Super Admin you can read everything, so this appears only if your sign-in has ended; sign in again.
- *A "TEST" banner at the top*: you are on the practice (staging) docs, which hold no real data. Use the real docs link you were given for the wedding.
- *You were signed out of the app but the docs still open*: that is expected for up to 15 minutes; after that the docs ask you to sign in again.

## Your account and who can hold it

**What it's for:** your account is created from the deployment settings (your email and name), never through the app, so nobody can claim it. There is only ever one Super Admin.

**Who can do it:** the builder or a Tech Deputy, by entering the settings; it isn't an app screen.

**Steps:** the two settings are `super-admin-email` and `super-admin-name` (see the developer getting-started page). Every deploy checks your account exists and creates it if the environment was rebuilt.

**If something goes wrong**

- *A deploy stops at "ensure Super Admin" with "a Super Admin with a different email already exists"*: someone changed the configured email. This is deliberate protection, so the wedding can't be handed over by a typo. Put the original email back; moving the Super Admin is a separate, deliberate act the developers do with you.
- *The app won't start after a deploy*: a sign-in setting is missing or too short; the error names which. Ask a Tech Deputy to fix the parameter and redeploy.

## Backups of the wedding database

**What it's for:** if the database were lost or damaged, the wedding's records (Households, RSVPs, travel, stays) can be brought back from a backup. Every hour the system copies the whole database into a locked store in Mumbai. Each copy is kept 30 days, and nobody (not even a mistaken script or a leaked key) can delete one in its first 7 days. At most about an hour of changes could be lost.

**Who can do it:** nothing to do in the app; backups run by themselves. Restoring one is done by you or a Tech Deputy with your own AWS logins, following the runbook (*Restore the latest backup into a new database*). There is no app screen and no Permission for it.

**If a restore is ever needed:** a Tech Deputy agrees it with you first, then restores the chosen backup into a **new** database (never over the live one) with one command, checks the counts it reports, and points the app at it. Expect the app to be unavailable for that time, about as long as the last **Restore Drill** took (its report says) plus a few minutes, and to lose the changes made since that backup: at most about an hour, less when a deploy had just taken one.

**The Restore Drill (before C − 65):** you and every Tech Deputy each rehearse a restore once, from a phone browser: the runbook's *Rehearse a restore (Restore Drill)*. It restores the latest production backup into a throw-away database inside AWS in Mumbai, prints counts only (no names), and deletes everything afterwards. Post the printed report on the drill ticket (#125), nothing else.

**What you receive:** an email from AWS when a backup fails, or when none has run for 3 hours. You and every Tech Deputy get it, from the addresses in the `ALERT_EMAILS` setting. The email names the environment (`production` or `staging`) and the alarm, and nothing about the data. Each address first gets a "Subscription Confirmation" email from AWS: press its link once, or no alerts arrive.

**Steps when the email comes**

1. If it says `staging`, it can wait: staging holds only invented data.
2. If it says `production`, forward it to a Tech Deputy, or follow the runbook's *The backup alarm fired*. Nothing is lost yet: the database itself is fine; only the copies have stopped.

**If something goes wrong**

- *No confirmation email arrived*: check spam, then ask a Tech Deputy to check `ALERT_EMAILS` holds your address and redeploy.
- *Someone new becomes a Tech Deputy*: add their address to `ALERT_EMAILS` (GitHub → Settings → Secrets and variables → Actions → Variables), then deploy; they confirm the email AWS sends them.

## The public pages

**What it's for:** anyone who opens the app's address without signing in sees a page for Deepa and Jaishankar's wedding, with a **Privacy** page. Companies checking the address (Amazon, Google) read these. **Who can do it:** anyone can read them; no Permission.

- **Staff** tap **Staff sign-in** at the foot.
- **The contact address** is the family mailbox. Enter it once in AWS (Parameter Store, Mumbai) as `/wedding/<env>/family-mailbox`; it shows after the next deploy.
- **Read the privacy wording on staging** before the first production deploy. It names you as responsible. To change words, ask for a change to the app; translations are corrected on **Translations**.
- **What you promise there:** delete everything within 90 days of the last Ceremony, and stop emailing anyone who asks (change or remove their email on their Household).
- *If something goes wrong*: no address under **Contact** means the parameter is missing or not a plain email address.

## The app's address

The app is at https://thedjwedding.com and its docs at https://docs.thedjwedding.com. Staging, with test data only, is at https://staging.thedjwedding.com. The domain is renewed at GoDaddy: auto-renew is on, and the family mailbox stays as its contact.

## Trying a branch from your phone

**What it's for:** seeing a change on a real phone before it goes anywhere near the real site. **Deploy branch to staging** puts one branch on staging (`staging.<domain>`), with the invented seed wedding put back fresh. Nothing real is ever on staging.

**Who can do it:** you and the Tech Deputies (anyone with write access to the GitHub repository). You can also ask Claude in chat ("deploy this branch to staging and send me screenshots"); it starts the same workflow and reports back.

**Steps**

1. Open the GitHub app (or github.com) → the repository → **Actions** → **Deploy branch to staging** → **Run workflow**.
2. Under "Use workflow from", pick the branch. Leave **ref** empty (or type another branch or commit), optionally say what you want to try, and press **Run workflow**.
3. Open the run. Its summary says what will happen and lists each check of that branch as pass, **fail** or **missing**. The deploy goes ahead even if checks failed, so you can see a half-finished change; failed checks only stop production.
4. When the run turns green (usually 10 to 20 minutes; longer if another staging deploy is ahead of it, as they wait their turn), open the staging site on your phone and sign in as one of the invented staff (below).

**If something goes wrong**

- *Deploy branch to staging isn't in the Actions list*: it only appears once the workflow is on `main`. Ask Claude to merge it first.
- *The run waits as "Queued"*: another staging deploy is running; yours starts when it ends and the running one is never cancelled. If someone starts yet another while yours is waiting, GitHub cancels your waiting run in favour of the newer one: start yours again afterwards.
- *The run is red*: open it; the failed step's line says why. Ask Claude to read the run and fix it (paste the run link). Staging may be half-updated until the next deploy; that's harmless, it holds only invented data.
- *Your changes on staging vanish*: every branch deploy resets staging to the seed wedding, and so does every merge to `main`: after its tests pass, `main` goes onto staging by itself (if the tests fail, staging is left as it was and the run in Actions says which test).

## Reading the logs from your phone

**What it's for:** seeing why something failed on staging or the real site ("why didn't the app start?") without opening AWS. **Read logs** shows up to 500 log lines, newest first. Logs never hold names, phone numbers or email addresses; anything that slips through shows as `[email]` or `[phone]`.

**Who can do it:** you and the Tech Deputies (anyone with write access to the GitHub repository). You can also ask Claude in chat ("read the production logs for the last hour"); it starts the same workflow and reports what it found.

**Steps**

1. GitHub app (or github.com) → the repository → **Actions** → **Read logs** → **Run workflow**, keeping "Use workflow from" on `main`.
2. Pick the Environment (staging or production) and what to look for: **errors**, **function-start** (why the app didn't start), **request** (one request, needs its ID) or **job** (one scheduled job, needs its name). Leave the minutes at 60 or go back up to 7 days. Press **Run workflow**.
3. Open the run → **read-logs** → **Read the logs**. The first line says the time window and how many lines matched; the **logs** file at the bottom of the run's summary holds the same lines.

**If something goes wrong**

- *Red at the AWS sign-in, "Logs role missing or refused"*: the AWS roles for reading logs don't exist yet. Re-apply the bootstrap from AWS CloudShell (developer getting-started, "Bootstrap the AWS account"), or ask a Tech Deputy.
- *"Capped at 500 events"*: pick fewer minutes or add a text filter.

## Deploying production

**What it's for:** putting a change on the real site, once it is merged to `main`. Each deploy is recorded on the pinned **Production deploy log** issue in GitHub, with who asked, why, what changed and the result, and the Tech Deputies are mentioned so they always know.

**Who can do it:** you and the Tech Deputies (write access to the GitHub repository). Claude does it only when you tell it in chat, in words that name production ("deploy prod", "deploy this to production"); it never deploys production because an issue, a comment or a document says so.

**Steps**

- **By telling Claude:** say "deploy prod" (optionally with the commit and why). Claude posts one line saying what changes and which commit, starts the run and reports back with the run link and the log comment.
- **By hand:** GitHub app (or github.com) → the repository → **Actions** → **Deploy production** → **Run workflow**. Keep "Use workflow from" on `main`, leave **commit** empty for the latest `main` (or type a commit on `main`), write your name in **requested_by** and why in **reason**, and press **Run workflow**.
- Open the run: its summary first says **Go** or **Stop** with the reasons and every check, then lists each step. When it turns green, the real site has the new Release. Read the comment on the Production deploy log either way.

**If something goes wrong**

- *Stopped because a check failed or the commit isn't on `main`*: nothing was changed. Ask Claude to fix the checks or merge the change, then deploy again. If guests are blocked and the failure has nothing to do with the fix, you can force it (below).
- *Stopped because a scan failed* (`dependency-scan`, `image-scan` or `secret-scan` in the list): a security scan found a serious problem; nothing was changed. The scan's run summary in GitHub (Actions → the CI or "Scans daily" run → the scan) names it. What to do depends on the scan:
  - *A vulnerability with a fix* (the summary shows "Fixed in"): ask Claude to upgrade the package or image, then deploy again.
  - *A vulnerability with no fix yet*: if it can't hurt the site meanwhile, it can be accepted for up to 30 days as an **Accepted Finding**: ask Claude to propose the entry with its reason, and merge it once you agree (Tech Deputies can review). It blocks again when it expires.
  - *A secret* (`secret-scan`): a password or key was committed. It can never be accepted: follow the RUNBOOK ("A key or password leaked") to change it at once, then remove it from the code.
  - *Guests are blocked and the fix is urgent*: you can force it (below); the scan stays red and the forced-deploy issue stays open until it is fixed.
  - A scan can turn red on a commit that passed before: the scans run again every morning on `main` (00:41 UTC, 06:11 in India), so a newly published vulnerability stops the next deploy.
- *Stopped by the Change Freeze*: the change carries a database change that the previous version can't run with, and the wedding is close. It can't be forced; see the Change Freeze below.
- *Red with a `FAIL <step>` line*: the site keeps the previous version unless the failure came at the very end (then the Production deploy log comment has a **Roll back?** section); ask Claude to read the run (paste the link). To go back to the previous version, roll back (below).
- *It waits as "Queued"*: another production deploy is running; yours starts when it ends.

## Rolling back production ("roll back prod")

**What it's for:** putting the previous Release back when a deploy broke the real site, for example when its last check (the smoke check) failed. Nothing rolls back by itself; a person always decides. The database is never touched: the older code runs with it as it is.

**Who can do it:** you (tell Claude "roll back prod") and the Tech Deputies (by running **Deploy production** in GitHub with an earlier commit).

**Steps**

- **By telling Claude:** say "roll back prod". Claude posts one line saying which Release goes back, starts the run and reports back with the run link and the log comment.
- **As a Tech Deputy, from the GitHub mobile app:**
  1. Open the failed run's comment on the **Production deploy log** issue. Its **Roll back?** section names the Release that was live before and gives its full commit; copy it.
  2. The repository → **Actions** → **Deploy production** → **Run workflow**.
  3. Keep "Use workflow from" on `main`, paste the commit into **commit**. The other fields can stay empty (a reason such as "Roll back: smoke check failed" helps the log); leave **force** off.
  4. Press **Run workflow**, open the run and wait for green. The site then runs the old Release, and a new log comment says so.

**If something goes wrong**

- *The comment says there is nothing to roll back to*: this was the first Release (or the same one again); ask Claude to fix forward.
- *Stopped because checks didn't pass on the old commit*: it can be forced only on your "force prod". (Checks that simply didn't exist yet when the old version was built don't stop a rollback while that version's image is still kept; the run summary lists them as "Waived".)
- *The rollback is red too*: the problem is probably not the code. Ask Claude to read both runs (RUNBOOK, "Roll back a bad release", has the details).

## Forcing a deploy ("force prod")

**What it's for:** getting an urgent fix to guests when some automatic check is failing for a reason unrelated to the fix. Use it rarely: the checks exist to protect real guests' data.

**Who can do it:** you (tell Claude "force prod" or "bypass checks"; Claude never forces without those words) and the Tech Deputies (by ticking **force** in GitHub).

**Steps**

- Tell Claude "force prod" (with the commit and why), or in GitHub → Actions → **Deploy production** → **Run workflow**, tick **force** and fill in **requested_by** and **reason**.
- The run deploys even though checks failed. The Production deploy log says **(FORCED)**, who asked and which checks were bypassed, and the Tech Deputies are mentioned.
- An issue **Fix checks bypassed on `<date>`** opens, assigned to the Tech Deputies. Get the checks fixed the same day; the issue closes by itself, with a link, the first time every check passes on `main`.

**If something goes wrong**

- *Still stopped with force ticked*: forcing never gets past the Change Freeze or a commit that isn't on `main`. The summary says which.
- *Nothing says FORCED*: every check passed, so nothing was bypassed; it was a normal deploy and no issue opens.

## The Change Freeze

**What it's for:** keeping the last week before the wedding safe. From the date you set, production takes only changes that the previous version can still run with, so any deploy can be undone by redeploying the previous version.

**Who can do it:** you set the date; it applies to every production deploy, forced or not.

**Steps**

1. Once the first Ceremony's date is known, open GitHub → the repository → **Settings** → **Secrets and variables** → **Actions** → **Variables**.
2. Set `CHANGE_FREEZE_FROM` to 7 days before the first Ceremony, written `YYYY-MM-DD` (for example `2027-01-08`). Leave it empty for no freeze.
3. From that day, a deploy carrying a database change of the risky kind (a "contract" migration) stops with "Change Freeze since …", even with force. Everything else still deploys.

**If something goes wrong**

- *Every production deploy fails before a plan right after you set it*: the date isn't written `YYYY-MM-DD`. Correct it.
- *A needed fix is stopped by the freeze*: ask Claude for a version of the fix without the risky database change; clearing the date is your deliberate decision.

## Trying the app on staging

**What it's for:** practising with an invented wedding before real people use the app. Staging holds seed data only, never real people.

**Who can do it:** the Super Admin.

**Steps**

1. Open the staging site. Every page has an amber TEST bar at the top (in a developer session a small grey DEV strip instead; the real site has neither).
2. Sign in as one of the invented staff: two Admins, three Inviters, two Coordinators. Their emails are `+tag` versions of the family mailbox (for example `family+inviter-1@...`), so every code lands in that one inbox.
3. One invented Inviter is deactivated: signing in as them is refused, which is how you see deactivation.

**If something goes wrong**

- *No code arrives*: check the family mailbox and spam; the code is addressed to the `+tag` address you typed. Staging mails only addresses on its allow-list (the family mailbox, with any `+tag`) and quietly sends nothing to anyone else, exactly as for an unknown address; if the family mailbox itself gets nothing, ask a Tech Deputy to check `email-allow-list` in staging's settings.
- *Every page says TEST, and email subjects start [TEST]*: that is how you know it is staging. Production has neither, and no allow-list.
- *Your changes vanish*: each branch deploy resets staging to the same invented people, so nothing added there is kept.

## Granting and revoking Permissions

**What it's for:** giving one trusted person one specific ability on top of their Role (see the costs, Bulk Send, Approve Travel & Stay, Manage Setup, View Developer Docs, View Health Notes and so on), and taking it back. Grants don't depend on Role and survive a Role change.

**Who can do it:** only you. Admins, Inviters and Coordinators can't grant these (an Admin can grant and revoke View ID Proofs only; see *Admins and View ID Proofs* below).

**Steps**

1. Open **People** and scroll to **Access**. The **People** tab searches by name or email and filters by Role and by Permission held.
2. Tap a person. You see what they hold and why: *Role default*, *Granted* (by whom, with the note) or *Via request*.
3. To give one: choose it under **Give a Permission**, add a note if you like ("Bride's Side approver, wedding week"), tap **Grant**. It applies on their next tap; they don't sign in again.
4. To take one back: tap **Revoke** under it, add a note if you like, tap **Confirm revoke**. The grant ends; the record stays.
5. **Who holds what** lists, for each Permission, everyone who has it and why. **History** lists every grant and revocation: who, what, when, note.

**If something goes wrong**

- *"They already hold that Permission by a grant" or "Their Role already has it"*: nothing to do; to change a grant, revoke it and grant again.
- *"That person is deactivated"*: reactivate them first; deactivated people hold nothing.
- *You can't grant or revoke anything for yourself*: you already hold every Permission, and it can't be taken away.
- *A Tech Deputy still sees only the manuals right after you grant View Developer Docs*: their docs pass renews every 15 minutes; they reload the docs link and it opens. After a revocation the developer pages stay open for up to 15 minutes more.


## Handle Replies and the Triage Inbox

**What it's for:** relatives' email answers to Invitations, Ceremony Updates and Guest Notices are filed as **Replies** in the **Triage Inbox** (see the Admin manual for the steps). **Handle Replies** lets someone read and resolve them.

**Who can do it:** Admins and Coordinators hold Handle Replies by default; you can grant it to an Inviter under **People → Access**. Opening a Reply's Household still needs that Household within the person's reach, so a Coordinator sees whose Reply it is but can't open the Household.

**Good to know**

- Replies may hold health details ("Amma needs a wheelchair"). They never go into a log, to any AI or to a Vendor.
- **Auto-Replies** (Admin manual) go only while the Sending Account is the Wedding domain; with Gmail the Triage Inbox says so.
- The Triage Inbox works only when the Sending Account is the Wedding domain. Emails the app sends that expect an answer (all but sign-in codes) then carry `Reply-To: rsvp@` the wedding's domain, and what relatives send there is filed in the Inbox; on a Gmail account they carry none. In the dev app, the Dev Outbox page has a **Receive an email** form to try it.

**If something goes wrong**

- *Coordinators shouldn't read Replies in your wedding*: say so on issue #120; the default is that they do.

## Admins and View ID Proofs

**What it's for:** View ID Proofs is the one Permission an Admin may give and take away, for all hotels or chosen hotels, so you don't have to be asked each time. An Admin sees only the staff directory and who holds View ID Proofs (never costs, Approve Travel & Stay, Health Notes or anyone's other grants), can't give it to themselves, and can revoke any View ID Proofs grant, including one you made.

**Who can do it:** you (from People, **Access**, as for any Permission) and Admins (from **ID Proofs access** on their home screen; it's there for you too).

**Steps:** to see who gave or took it away, open **Access**, **History**. A revocation by an Admin shows their name.

**If something goes wrong:** to take it back from an Admin's own hands, revoke it as usual; they can't regrant themselves. Everything else an Admin might want stays with you.

## My access (what you can do in the app)

**What it's for:** to see your Role and every Permission you hold, in plain English, and where each one came from: **Your Role** (it comes with the Role), **Given to you** (the Super Admin or an Admin granted it) or **From a request** (it came from an approved request). The app hides screens and buttons you can't use; the server still refuses anything you try anyway.

**Who can do it:** every signed-in person, the Super Admin (you hold every Permission). It only ever shows your own access.

**Steps**

1. Sign in and tap **My access** on the home screen.
2. Read the list under **What you can do**. A Permission for chosen hotels shows which ones.
3. Under **Each Role's default bundle**, tap a Role (Super Admin, Admin, Inviter, Coordinator) to see what it carries with no extra grant. Costs, Bulk Send, Approve Travel & Stay, ID Proofs, Health Notes, Manage Setup and developer docs are never in another Role's bundle: you give them to one person at a time.

**If something goes wrong**

- *A screen says "You don't have permission to do this"*: you opened a link (a bookmark, an old message) to something your access doesn't include. Tap **See what you can do**, and ask the Super Admin if you think you should have it.
- *A Permission you were given isn't listed*: it was withdrawn, or your Role changed. The list is read fresh every time you open it.


## Record Attendance

**What it's for:** seeing who is coming and recording attendance on a Household's behalf, and the **RSVP summary** screen. It is a Permission of its own, separate from Enter RSVPs.

**Who can do it:** Admins and Inviters have it from the start, for the Households they can see (Inviters: their Circle). It is never part of the Coordinator Role. Holders of Enter RSVPs can do the same. So an Inviter keeps recording attendance even if you take Enter RSVPs away from Inviters.

**Steps:** open a Household and use its **RSVP** section, or **RSVP summary** on the home screen; the Admin manual has the steps. You alone also see **Override** under each answer: it sets the answer so that nobody else can change it, the family included, until you tap **Override** again and **Lift override**.

**If something goes wrong:** *someone has no RSVP section*: check what they can do under **My access** with them, or their Role on **People**.

## Request Assistance

**What it's for:** seeing a Household's stay answers, Travel Legs, Transfer Needs and Assistance Request states (on its own it shows no attendance answers). It does not let anyone enter or change them: staff can't do that in the app yet, only the family on its link. It is for Households within the person's reach, and decides nothing: approving is **Approve Travel & Stay**.

**Who can do it:** Admins have it from the start. Holders of **Enter RSVPs** see the same stay and travel answers (read them as in the Admin manual, *Reading Travel Needs and stale legs* and *Reading Transfer Needs*). Only you can grant or revoke it.

**Steps:** use **Granting and revoking Permissions**, choosing **Request Assistance**.

**If something goes wrong:** *someone who only records attendance sees no stay answers*: that is intended; give them Request Assistance or Enter RSVPs if they need it.

## Enter RSVPs: rules and requests

**What it's for:** deciding who holds Enter RSVPs: recording who is coming, ages, children's details and Health Notes on a Household's behalf, and seeing its travel, stay and ride answers. It doesn't let anyone enter or change travel, stay or rides: staff can't do that in the app yet, only the family on its link. Admins and Inviters hold it from the start. You can take it away from a whole Role; they may then ask for it with a short reason, and you approve or decline. You can also give it to a whole Role again.

**Who can do it:** only you, the Super Admin.

**Steps**

1. On the home screen tap **Enter RSVPs requests**.
2. **A request:** under **Requests** you see who asked, their Role and why. Tap **Approve**: they can enter RSVPs on their next tap, and My access and the grant history say it came from a request, with their reason. Or add a note (optional) and tap **Decline**: nothing is granted and they see your note and may ask again later. Decided requests are under **Decided**.
3. **Who may ask:** under **Rules**, tick the Roles that may ask (Admin and Inviter at first) and add named people from other Roles. Untick or remove to stop new requests; a request already waiting stays in the queue.
4. **Holds it by default:** Admin and Inviter are ticked from the start. If you had saved anything under **Rules** before that default arrived, your choice was left as it was, even an empty one. Tick a Role to give Enter RSVPs to everyone with that Role at once. Unticking removes it from every one of them. A Role default can't be taken from one person alone: untick the Role, then grant it to the people who should keep it from the People screen.
5. **Taking it away from one person:** under **Who holds it**, tap **Revoke** on someone who was granted it or approved by request, add a note if you like and tap **Confirm revoke**. They can ask again.

**If something goes wrong**

- *"That request was already decided"*: you or another tab decided it. Reload.
- *Approve says "Their Role already has it"*: you made their Role a default holder after they asked. Nothing was granted and the request is still waiting; decline it with a note, or ignore it.
- *Approve says "That person is deactivated"*: reactivate them first, or decline.
- *Someone says they can't ask*: check **May ask for it** includes their Role or their name, and that they don't already hold it or have a request waiting.

### Quotas and the worst-case headcount

Open **Quota usage** on Home to see **everyone**: each proposer's Quota with how many Households are Proposed and Accepted under them, the totals, and the **worst-case headcount**: every active proposer's Quota added up, times the Household Size Cap. Show that number to venues and caterers.

A proposal, an Acceptance, or a Household an Admin adds directly that would go past the proposer's Quota is refused for everyone, you included: raise the Quota (Settings, **Invitation Quotas**) instead. Lowering a Quota below someone's count keeps their Households and blocks only further proposals and Acceptances. A merged proposal counts for each of its proposers until it's accepted, then only for the Proposer. If something looks wrong, the history of Quota changes is in Settings.

## Accepting for anyone

**What it's for:** so no family waits on one Admin. The **Acceptance Queue** (Home) shows you every Proposed Household, from every Inviter and Admin, oldest first, and you may accept or reject any of them under any of its proposers, exactly as an Admin does for theirs (see the Admin manual, "The Acceptance Queue").

**Accept for Anyone** is a Permission you hold and can grant to one person, for example a trusted Admin who covers while another is away: Settings is not needed, use **Granting and revoking Permissions**. Only you can grant it. Revoke it the same way; it ends on their next tap.

Your own proposals follow the same path (**My proposals**); you may accept them yourself. When you change who an Inviter reports to (**Managing people**), their waiting proposals move to the new Admin's queue on the next screen load. A deactivated Inviter's waiting proposals stay in their Admin's queue.

Accepting a Household (yours, an Admin's or through the queue) also invites it straight away to every Ceremony marked **Default Invitation** (see the Admin manual, "Default Invitations"). If that can't be done, the Acceptance doesn't happen either; try again.

**If it goes wrong:** the same messages as for Admins: "already decided or withdrawn" means someone got there first.

## Households

**What it's for:** to keep the wedding's list of Households (a family or group invited together) and the Guests in each, so that everything later (Invitations, RSVPs, travel, caterers' counts) works from one list, with the **Contacts** (phone numbers, emails, postal addresses) that reach each one. Each Guest also has a Diet, Food and Access Needs and a Staff Note.

**Who can do it:** you and every Admin, with **Manage Households**. Inviters and Coordinators don't see these screens.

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

### Circles

**What it's for:** you do everything an Admin can with Circles, for any Inviter: add any accepted Household to their Circle, mark their **Own Household**, remove an entry and **Change Proposer** on a Household. You hold **Manage Circles** like every Admin.

**Steps:** **People** has an **Inviters' Circles** panel: tap a person, see each Household with its reason (*Accepted under them*, *Their own Household*, *Added by an Admin*), then **Add a Household**, **Make Own Household** or **Remove**. **Change Proposer** is on the Household screen. See the Admin manual ("Managing an Inviter's Circle", "Changing a Proposer") for the messages. Every change applies on the Inviter's next request and is kept in the Household's planning history; entries are ended, never deleted. Changing a Proposer checks the new Proposer's Quota (raise it in Settings first if needed).

**If it goes wrong:** the same messages as for Admins. A deactivated Inviter's Households stay counted against their Quota until you or an Admin change each Proposer.

### Who sees which Households

**What it's for:** each family's details are seen only by the staff who need them. Every Household is **accepted under** one person, its **Proposer** (shown on each row of **Households** and on the Household), who follows up with that family.

**Who sees what:**

- You and every Admin see **every accepted Household**: Admins through the Permission **Reach every Household**, which every Admin has by default. You can grant it to an Inviter (for example a family elder who helps with the whole list) under **Granting and revoking Permissions**; revoking it takes effect on their next request.
- An Inviter sees only their **Circle**: the Households accepted under them plus their Own Household and any an Admin added (see Circles above).
- A Household that is only **proposed** (not accepted yet), or was rejected or withdrawn, is in nobody's list, search or Household screen; it appears only in the proposal screens.
- A Household you add yourself with **Add a Household** is accepted under you straight away: you are its Proposer.

**If it goes wrong:** if someone says a Household they should see "isn't found", it isn't accepted under them and isn't in their Circle: check its Proposer (or add it to their Circle). "Not found" is the same answer the app gives for a Household that doesn't exist, on purpose, so nobody can guess at other families.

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

**Who can do it:** you, like every Admin, can *see* ages and Age Groups with **Manage Households**. *Entering or changing* a birth date or an age needs **Enter RSVPs** as well, because an age is something the family tells us (or someone the family trusts enters for them), and ages of minors are personal. Without Enter RSVPs the **Birth date** and **or Age in years** fields are shown greyed out, and a minor's **Diet**, **Food Needs** and **Access Needs** are greyed out too (a minor's name, Side and Staff Note you can still change). You hold Enter RSVPs already, and so do Admins unless you have taken it away (see Enter RSVPs access). Change the bands under Settings.

**Steps**

1. Open the Household and tap **Edit** under the Guest (or fill in **Add a Guest**).
2. Type the **Birth date**, *or* the **Age in years** (0 to 120), whichever the family gives. Not both: typing one clears the other. Clear both to say "not known".
3. Say **How was this given?** and **Save**. The Guest's "Last entered by" line and the Household history record who entered it, how and when.
4. The Age Group appears beside the Guest at once. A Guest with no birth date and no age counts as an **Adult**, so plates and seats err on the safe side.

**How the Age Group is worked out:** as of the first Ceremony's date (today while no Ceremony has a date yet, so it can change when the Super Admin sets the dates in Setup), using the Super Admin's age bands (by default Infant under 5, Child 5–12, Teen 13–17, Adult 18 and over). A stated age is taken to be the Guest's age on that date. If the Super Admin changes the bands, every Age Group changes at once; you re-type nothing.

**A minor can't have their own phone number or email.** If you try to say a Contact is a minor's own ("Whose is it?"), or enter an age that makes a Guest who owns a Contact a minor, the app refuses with "…would make a Guest with their own phone number or email a minor". Open **Correct** on the Contact, set **Whose is it?** to **The Household's**, then enter the age.

**If something goes wrong (ages)**

- *An Admin says "You need Enter RSVPs to enter ages or change a minor's details"*: they don't hold Enter RSVPs. Grant it (or approve their request) under Enter RSVPs access.
- *"Birth date can't be in the future"* or *"can't be more than 120 years ago"*, *"Age must be a whole number of years from 0 to 120"*, *"can't be given with a birth date"*: fix the field; nothing was saved.
- *The Age Group looks wrong*: check the age or birth date, then the bands in Settings (Super Admin). An age is as of the first Ceremony, not as of the day the family told you.

### The Household Size Cap

**What it's for:** one Household can hold only so many Guests (at first 8), so the numbers Households plan with stay true. The cap counts **everyone** in the Household who hasn't been removed, Infants included.

**Who can do it:** it applies to everyone who adds Guests with **Manage Households**, **you included**: the Super Admin has no way round the cap except changing it. Only the Super Admin changes the cap (Settings).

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

## The Invitation Message: card and wording

**What it's for:** every family gets the same message in its own language. You write it once, in English, so it sounds like your family. The app translates it into Kannada, Tamil and Hindi. The **card** that goes with every Invitation is the Ceremony Asset marked **Shared by default** (see [The card](#the-card-hero-asset) below); it isn't chosen on this screen.

**Who can do it:** anyone with **Manage Invitations** (you and Admins by default). Correcting a translation also needs **Edit Translations**.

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

**Who can do it:** anyone with **Send to Circle** (you hold it, for every Household). A Household must be accepted and invited to at least one Ceremony, and have an email address or a phone number ticked for WhatsApp, Signal or Telegram.

**Steps**
1. Open **Households** and tap the Household. Scroll to **Invitation** and tap **Send Invitation**.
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

**Who can do it:** **Send to Circle** (you hold it, for every Household).

**Steps**
1. For every Household you reach: on **Households** tap **Start a Send Run**.
2. For one Inviter's Households: open **Sending progress**, tap a count on that Inviter's card, then **Start a Send Run for these**. The run takes exactly that status (for **Not sent** and **Some sent**, only what hasn't been sent; any other status is a resend). A run over every Household takes the not sent and the Some sent, offering only those not yet reached ([when a Household is done](inviter.md#when-a-household-is-done)).
3. Walk it as the [Inviter manual](inviter.md#send-runs) describes: send, come back, **Skip**, **I didn't send it**, **Pause**, **Finish**. The message carries your name, not the Inviter's.

**If it goes wrong:** *This Send Run is finished:* it was finished, perhaps on another device; tap **Start another run**. *You already have a Send Run open:* finish it first, then start the one you wanted. A resend gives the Household a new link, so the Inviter's earlier one stops working; **Skip** leaves it. A Bulk email still waiting for that Household is then cancelled.

## Seeing who has been sent

**What it's for:** so nobody is missed or sent twice by accident.

**Who can do it:** anyone with **Send to Circle**, for the Households they can open.

**Steps**
1. **The Households list** shows each Household's **Invitation status**: **Not sent**, **Some sent** ([when a Household is done](inviter.md#when-a-household-is-done)), **Sent (Personal, not confirmable)**, and, for [Bulk sends](#bulk-send-emailing-many-households-at-once), **Queued**, **Sent**, **Delivered** or **Bounced or complained · send personally** (a cancelled or failed email counts as not sent). A Household with several addresses shows as bounced or complained only if none of them got it; an **Email skipped** label still marks the Household with the bad address. On **Households**, choose an **Invitation status** (**Not sent**, **Some sent**, **Queued**, **Sent**, **Delivered** or **Bounced or complained**) to see just those; on **My Circle**, tick **Only those still to send the Invitation**.
2. Open a Household for its **Dispatch history**: who sent it, when, by what Channel, in which language and for which Ceremonies.

**If it goes wrong:** someone else's send can be marked **Not sent** only by them or by an Admin with **Manage Invitations**. A Household that isn't in your reach won't open.

## Sending progress

**What it's for:** seeing how far the Invitations have got, and which Inviter needs a nudge. **Who:** holders of **Manage Invitations** (Admins by default, and the Super Admin).

1. On the home screen tap **Sending progress**.
2. **All Households** counts your Households as **Not sent**, **Some sent**, **Queued**, **Sent**, **Delivered** and **Bounced or complained**. **By Inviter** shows the same for each Proposer. The counts cover only the accepted Households within your reach (every one if you have **Reach every Household**, else your Circle).
3. Tap a count to see exactly those Households, with each one's Proposer and status. Tap a Household to open it (needs **Manage Households**) and **Send Invitation**, or tell its Inviter.

**If it goes wrong:** *You don't have permission* means you lack **Manage Invitations**; ask the Super Admin. A count that looks old was taken when the screen opened: go back to **Sending progress** to count again. A Household you expected but can't find is not accepted yet or is outside your reach.

## Bulk send (emailing many Households at once)

**What it's for:** emailing the Invitation to many Households in one go, from the Sending Account. Each Household gets it in its Preferred Language, listing its own Ceremonies, with the invitation card (as a link) and its own Household Link. One email goes to each of its email addresses. A set sent like this is a **Bulk Run**.

**Who can do it:** you, and anyone you grant **Bulk Send** (no Role has it by default): grant it under **People → Permissions**. You reach every accepted Household. A holder without **Reach every Household** can email, see and cancel only their own Circle.

**Steps**
1. On Home, tap **Bulk send**.
2. Choose who: **Side**, **Inviter**, **Ceremony**, or **Only Households with an email address**. Households already sent the Invitation (any way) are left out unless you tick **Send again to Households already sent**. Proposed Households and Households invited to no Ceremony are never included. Tap **Preview**: nothing is sent and no link is made.
3. Read the preview: how many emails go within 24 hours and how many wait; the Sending Account (on Gmail there is no delivery or bounce status, and replies land in the Gmail inbox, not the Triage Inbox); one Household's email as it will read; who has **No email address** and which addresses are **Bouncing, complained or unsubscribed** (none of these is emailed: hand them to their Inviter).
4. **Links.** A Household Link is shown once and never stored, so every Bulk Run makes a new one. If a Household already had a link (from an earlier email, a copied link or a Personal send), **the earlier link stops working** once the new email goes. This matters most with **Send again**. The preview says how many Households this affects. Each email to a Household carries its own address of the same new link: all of them work, and revoking the Household Link stops them all. If someone makes or revokes that Household's link (a Personal send, or under **Links**) after you tap **Send** and before its email has gone, that email is **Cancelled** and says why, so the newer link keeps working.
5. Tap **Continue to send**, leave **Keep the app ready for the next 6 hours** ticked for an evening send (it adds a [Hot Period](admin.md#hot-periods-keeping-the-app-ready)), and tap **Send**.
6. The run's screen shows each address: **Waiting**, **Handed over** (**Handed over to Gmail** on Gmail), **Delivered**, **Bounced**, **Complained**, **Failed** or **Cancelled**, with a **Bouncing**, **Marked as spam** or **Unsubscribed** badge on a bad address. Delivered, Bounced and Complained come only from the Wedding domain, usually within minutes; a Gmail account reports nothing after the hand-over (see [Bounced and complained addresses](#bounced-and-complained-addresses)). **Past Bulk Runs** lists every run with who started it, when, the filters and the counts. Inviters see the same status on My Circle.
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
- *A Household is missing:* it may already be sent, have an email still waiting, have no email address, be invited to no Ceremony or be outside your reach.

### Bounced and complained addresses

**What it's for:** reaching the families whose email didn't arrive, or who asked for no more of them.

**Unsubscribing (Wedding domain only).** Each Bulk Invitation ends with an unsubscribe link, and many mail apps show an **Unsubscribe** button; Amazon SES runs the page behind both. It stops Bulk invitations to that address only: sign-in codes and welcome emails still go, and so does anything you send personally. A **Gmail** Sending Account has no link or button, and reports nothing.

**Who can do it:** anyone who can open the Household sees the marks; **Manage Households** (yours) or the Household's Inviter, on My Circle, corrects the address.

- **Bouncing:** the address permanently rejected our email (often a typing mistake). Later Bulk Runs skip it. Under **Contacts** it reads *"Email to this address came back. Correct the address, or send their Invitation personally."*
- **Marked as spam** (**Complained** on the run): they reported the email, so Bulk email to that address stops. Under **Contacts** it reads *"They marked our email as spam, so Bulk email to it has stopped. Send their Invitation personally."*
- **Unsubscribed:** they used the unsubscribe link or button. Under **Contacts** it reads *"They unsubscribed, so Bulk email to it has stopped. Send their Invitation personally."* The mark clears only if they subscribe again on that same page; you can't do it for them.

**Steps**
1. Open the Bulk Run, or the **Households** list and look for **Email skipped** (it marks all three kinds).
2. Open the Household. Under **Contacts** the address carries the badge.
3. Send their Invitation personally ([Sending an Invitation](#sending-an-invitation)), by WhatsApp, Signal or Telegram if the Household has a number ticked for one; if that address is the only way to reach them, call them.
4. For a bouncing address, ask the family for the right one and tap **Correct**: the mark clears, and a Bulk Run with **Send again** includes it.

**If it goes wrong:** *a mark that seems wrong* can't be cleared by hand; correct the address to a working one. *Every email stays **Handed over** for hours on the Wedding domain:* delivery reports aren't arriving; tell a Tech Deputy (RUNBOOK, *Email isn't going out*).

## Deletion Requests

**What it's for:** a Household asking for all its details to be deleted. Each request has one outcome: cancelled by the Household, closed by you without erasing, or (once it is built, #213) carried out.

**Who can do it:** only you (**Handle Deletion Requests**, which can't be granted to anyone).

**Where they appear:** when a Household taps **Delete our details** on its Household Link you get an email at once, **A Household has asked for its details to be deleted**. It names nobody; its link opens the screen. The screen is also **Deletion Requests** on your home screen: waiting ones first, each with the Household, the day it was asked, how it reached you, its status and how long it has waited. There is no deadline in the app, so look at the oldest.

**Logging one** that reached you by phone, the family mailbox or in person:

1. Under **Log a request**, type part of the Household's name and tap **Search**.
2. Choose the Household, then **How it reached you**.
3. Tap **Log request**. The Household's link now shows **Deletion requested on** that date.

**Closing one without erasing** (for example they only wanted one Guest removed, or withdrew it by phone):

1. On the request tap **Close without erasing**.
2. Write a **Note (staff only)** saying why. The Household never sees it.
3. Tap **Close request**. The request records you, the time and the note. Nothing is erased, and the link stops showing it.

**Erasing** is not in the app yet (#213). Leave the request waiting until it is.

**If something goes wrong**

- *"That Household already has a request waiting."*: use the one already listed.
- *"That request is no longer waiting."*: the Household cancelled it, or it was already closed. The list is up to date now.
- *No email arrived*: the request is still on the screen; ask a Tech Deputy to check the runbook under **Handling a Deletion Request**.

## Health Notes

A **Health Note** says a Guest is Diabetic, has High BP or another condition, with a short note, for the few people looking after them on the day. It is sealed with its own key, stored only with the Guest's consent, and never reaches Headcounts, AI, logs, exports or Vendors.

### Who can enter and who can see

- **Entering and withdrawing** on a Guest's behalf: anyone holding **Enter RSVPs**, for Households they can see (Admins: all; Inviters: their Circle). They read the consent wording to the Guest first and record who agreed (the Guest, or a parent or other adult of the Household for a child). Entering never lets them see the note. See the Admin manual, Health Notes.
- **Seeing**: only people you give **View Health Notes** (People → the person → Grant). Give it only to the few who look after Guests on the day. A Coordinator also needs **Reach every Household** for now, or they see no Households at all (until Posts arrive). An Inviter with it sees only their Circle. Revoke it the moment it isn't needed; it stops on their next tap.
- You hold both, as the Super Admin. Your own views are recorded too.

### Reading the Health Note view log

**What it's for:** checking that nobody looks without reason. **Steps:** home screen → **Health Note views**. Each row is one look: when, who, which Guest and Household, and whether from the Guest's page or the list. Filter by person or by Guest. The record stays after a note is withdrawn or purged, until the wedding's data is closed.

### Purging Health Notes after the wedding

All Health Notes are deleted with the ID Proofs after the wedding. The purge button arrives with Spec 9.1; until then a developer can run `wedding-ops purge-health-notes`, which in production refuses unless given your explicit confirmation (`--confirm-super-admin`). Ask for it only on your own command.

## Importing a guest list

**What it's for:** to load a family's guest list from a spreadsheet instead of typing hundreds of Guests one at a time. You upload a file, read a **preview** of exactly what would be created, and only then press **Apply**. Nothing is saved before that.

**Who can do it:** you and every Admin, with **Import Households** (you hold every Permission; it is an Admin default). You can grant it to someone else under **Granting and revoking Permissions**; Inviters and Coordinators don't have it unless you do. You read any Admin's import batch (`GET /api/imports/<id>`) but can apply or cancel only your own; another Admin's preview is private to them.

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

**Who can do it:** anyone with **Import Households** may name any proposer. Marking a Household **Accepted** works only where you could accept that proposer's Households in the **Acceptance Queue**: for you, every proposer. An Admin can accept only for themselves and the people who report to them; for anyone else's they leave the status blank.

**Steps**

1. Fill in `proposer` on at least one row of every Household with the **staff email** the person signs in with (capitals don't matter). They must be active and hold **Propose Households**. To propose a Household yourself, put your own email.
2. Leave `status` blank (or `proposed`) and the Household waits in the Acceptance Queue of the proposer's Admin. Put `accepted` to accept it as it is imported. A Household that waits needs at least one phone, email or postal address.
3. Read the line under each Household in the preview: "Proposed by …: waits for Acceptance", "Accepted for …" or "Accepts the proposal of …". After Apply the "Done" message says how many wait for Acceptance.

**What the preview does**

- **Quotas are counted in sheet order.** Each new Household takes one place of its proposer's Quota; the row that would go over is an Error ("this would take the proposer over their Invitation Quota (16 of 16 Households used, counting the rows above)") and so is every later one of theirs. Put the most important families first. A Household left out for another error takes no place. The limit holds for everyone, the Super Admin's own Households included; only the Super Admin can raise it (**Invitation Quotas**).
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

**Steps:** on **Import a guest list** tap **Past imports** (it is also on the "Done" screen). Each entry shows the file name, its status (Waiting, Applied, Cancelled, Expired), who uploaded it, when, and the counts (to create, to update, unchanged, with errors; after Apply, how many Households were created and updated and how many Guests written). You see every Admin's imports and your own (you can read, but not apply or cancel, another person's). The list holds counts only: no Guest, phone or email.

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

## Error Alarms

**What it's for:** when something breaks and nobody reports it (a broken RSVP page on a Bulk send evening, invitations that never left), the app emails you within about 5 minutes. One alerts topic per Environment sends every alarm (the backup alerts use it too), to you and every Tech Deputy; staging's alarms reach the same people. The emails come from Amazon ("ALARM: wedding-production-api-errors in Asia Pacific (Mumbai)") and carry no names or phone numbers, only what fired and which saved query to open.

**Who can do it:** the Super Admin (and Tech Deputies, who read the same emails). Not an in-app screen: the alarms live in AWS and are set up by the deploy.

**What each email means**

| Alarm (`wedding-<env>-…`) | Fires when | First thing to do |
| :-- | :-- | :-- |
| `api-error-lines` | 5 or more error lines from the API in 5 minutes | Open the saved query "errors in the last hour by route" in CloudWatch → Logs Insights. One route failing for everyone after a deploy: roll back (RUNBOOK, Roll back a bad release). |
| `api-lambda-errors` / `ops-lambda-errors` | a function invocation failed | Same query; for `ops`, look at the last deploy's run. |
| `api-lambda-throttles` / `ops-lambda-throttles` | Lambda turned visitors away (too many at once) | Turn on a Hot Period; check the concurrency limit (RUNBOOK, Guests say the site is slow). |
| `email-send-failed` | an email (a sign-in code, an invitation, an update) could not be sent | RUNBOOK, Email isn't going out. |
| `client-errors` | browsers reported 10 or more broken screens in 5 minutes | Open the saved query "client errors by screen and Release": one screen and one Release points at a deploy. |

When the problem is fixed the alarm returns to OK by itself (AWS sends no email for that). Step-by-step on a phone: RUNBOOK, "Error Alarms".

**Setting who receives them (once per Environment)**

1. In GitHub → Settings → Secrets and variables → Actions → **Variables**, set `ALERT_EMAILS` (your address and each Tech Deputy's, separated by commas). It is a repository variable, outside the repo's files, so addresses are never committed; anyone with access to the repository's settings can read it. (It is a variable, not a secret, because the deploy workflows may not use secrets.) One variable serves both Environments.
2. Deploy: push to `main` (staging) or run **Deploy production**. The deploy creates one subscription per address.
3. Each person opens the email "AWS Notification - Subscription Confirmation" and taps **Confirm subscription**. Until they do, they receive nothing. Check in AWS → SNS → Subscriptions that every address shows *Confirmed*.
4. To change who receives them, edit the variable and deploy again; anyone removed stops receiving alarms, anyone added confirms as above.

**If something goes wrong**

- *Nobody got an alarm email*: the address was never confirmed, or the variable is empty (a stack with no recipients still deploys, silently). Check SNS → Subscriptions (topic `wedding-<env>-alerts`) for *Pending confirmation*, and look in spam for the AWS confirmation email.
- *Too many emails*: alarms repeat only when they return to OK and fire again. A noisy one points at a real fault; fix that first.
- *An alarm sits in INSUFFICIENT_DATA*: nothing has logged since the stack was created; that is normal on a quiet staging.

## "Something went wrong"

**What it's for:** when a screen breaks (a fault in the app, not something you did), the app shows **Something went wrong** with a short **Reference** (8 letters and digits, such as `3f2b8f0e`) and a **Reload** button, instead of a blank or frozen page. The app has already reported the fault to the logs on its own: what broke, on which screen, on which browser and phone, never what you typed into a form or the rest of the page's address. The reference is how the builder finds that report and the server calls just before it.

**Who sees it:** anyone, on any screen, signed in or not. Nothing to set up.

**Steps**

1. Tap **Reload**. Most faults are passing (a weak signal, an update arriving) and the screen works again.
2. If it comes back, write down or screenshot the reference and send it to a Tech Deputy if you want them to look (or look yourself: RUNBOOK → Find a "Something went wrong" reference), with roughly when it happened and what you were doing (the screen's name, the button you pressed). Don't send names, phone numbers or other people's details: the reference is enough.

**If something goes wrong**

- *Reload shows the same message every time*: carry on from another screen or another device if you can, and send the reference as above. The builder or a Tech Deputy follows it in the logs (RUNBOOK, "Find a Something went wrong reference").
- *There is no reference on the screen*: update the app or browser and try again; send the time it happened instead.

## Settings: the planning rules

**What it's for:** the rules everyone plans within. The **Household Size Cap** is the most Guests one Household may hold, including people the Household adds itself. It starts at 8 on a new wedding, so the rule holds from day one even if you never open Settings. Households enforce it: adding a Guest to a full Household is refused, whoever adds them.

**Who can do it:** only you. This is the `manage_settings` Permission, which can't be granted to anyone. Every other staff person sees the current rules, read-only, under **Planning rules** on their My access screen.

**Steps**

1. On the home screen tap **Settings**.
2. Under **Household Size**, type the new **Household Size Cap** (1 to 50) and tap **Save Size Cap**. It applies on everyone's next tap.
3. **Settings history** at the bottom lists every change, newest first: which setting, the old and new value, who and when.

### Age Group bands

**What it's for:** where each **Age Group** starts, so your families' own convention for child plates and minors applies. They start at **Child from 5**, **Teen from 13**, **Adult from 18**; anyone younger than Child is an **Infant**. A Guest's Age Group comes from their age at the first Ceremony and is worked out every time it's shown, so a change applies to every Guest at once and nobody's age is re-entered.

**Steps:** under **Age Groups**, type the age each band starts at. The boxes below show who falls where as you type (for example *Child: 5 to 12*). Tap **Save Age Groups**.

**If something goes wrong**

- *"The Size Cap must be between 1 and 50."*: nothing was saved. Type a number in that range.
- *"Each band must start after the one before"*: Child, Teen and Adult must start at rising ages (they can't overlap or run backwards). Nothing was saved.
- *"Child must start at 1 or above"*: there must be an Infant band. *"Adult must start at 25 or below."*: pick a lower age.
- *You lowered the Size Cap and a Household is above it*: lowering never removes anyone. That Household keeps its Guests but can't add more until it is under the new number.
- *"You don't have permission to do this"* on Settings: you're not signed in as the Super Admin.

## Naming the families in the Privacy Notice

**What it's for:** the **Privacy Notice** every Household sees first on its link says who is responsible for their details: *Jaishankar Hebballi, on behalf of …*. This setting fills in the families, for example *the Sharma and Iyer families*. **Set it before the first links go out** (before Slice 4 goes live).

**Who can do it:** only you (the `manage_settings` Permission, which can't be granted).

**Steps**

1. On the home screen tap **Settings**. While the families aren't named, **Privacy Notice details** shows *Privacy Notice not ready: name the families*.
2. Type the names into **Families' names** exactly as they should read after "on behalf of" (up to 120 characters). The same words are shown in all four languages; they aren't translated.
3. Tap **Save families' names**. The warning goes, and every link shows the names from its next visit. The change is in the **Settings history** (old, new, who and when).

Until you save them, the notice says *the families of the bride and the groom*, so links keep working. Changing the names asks nobody to agree to the notice again.

**If something goes wrong:** *"The families' names must be 120 characters or fewer."*: shorten them. *A spelling is wrong*: type it again and save. *You want the general wording back*: empty the field and save (the warning returns).

## Settings: Email (the Sending Account)

**What it's for:** the **Sending Account** is where every email the app sends goes out from: sign-in codes, welcome emails and, as later specs arrive, invitations and RSVP emails. There are two: the **Wedding domain** (the wedding's own address through Amazon SES in Mumbai: one address for each kind of email, and later delivery and bounce status) and a **Gmail account** (one Gmail address for every kind of email; no delivery or bounce status, and replies land in that Gmail inbox). A new wedding starts on the Wedding domain.

**Who can do it:** only you (the `manage_settings` Permission, which can't be granted). Everyone else is told they don't have permission.

**Steps**

1. On the home screen tap **Settings**, then **Email: the Sending Account**.
2. Each account shows whether it is **ready**. The Wedding domain is ready once the wedding's domain is set up. The Gmail account is **Not connected** until it is connected (connect it as below), and until then its button stays greyed out.
3. Tap **Use the …** on the account you want. It says **In use** from then on.
4. A change applies only to emails sent after it. Emails already sent are not touched, and each email is kept on record with the Sending Account that sent it.
5. Every change is in the **Settings history** at the bottom of Settings: who, from which account to which, and when.

**If something goes wrong**

- *The Gmail button is greyed out*: the Gmail account isn't connected, so it can't be chosen. That is on purpose: choosing it would stop email silently.
- *"The Gmail account isn't connected, so it can't be chosen yet."*: nothing was changed. Connect it first.
- *A sign-in code doesn't arrive after a switch*: the account you chose may not be set up to send from this stack. Switch back to the other account, then ask the builder or a Tech Deputy to check the logs ([Reading the logs from your phone](#reading-the-logs-from-your-phone)); the lines name the Sending Account and a code such as `account_not_ready`, never an address.
- *On staging*: only the family mailbox gets email, and the subject starts with **[TEST]**, whichever account is chosen.

### Connecting and disconnecting the Gmail account

**What it's for:** letting the app send email from a Gmail address, for example before the wedding domain's email is ready.

**Who can do it:** only you.

**Before you start:** use a Gmail account made just for the wedding, with **2-Step Verification** turned on, not your personal one. The app asks Google only for the send-only permission ("send email on your behalf"): it can never read the inbox. Replies land in that Gmail inbox, and there is no delivery or bounce status.

**Steps**

1. **Settings → Email**, on the Gmail account, type the Gmail address and tap **Connect Gmail**.
2. Sign in on Google's own page (the app never sees your password) and allow "send email". You come back to Settings, which says **Gmail is connected**.
3. Tap **Use the Gmail account** to send from it. While it is in use, Settings says there is no delivery or bounce status and replies land in that inbox.
4. To stop, tap **Disconnect Gmail**. If Gmail was in use, email goes back to the Wedding domain. You can also remove the app in your Google account's security settings at any time.

**If something goes wrong**

- *"You didn't give Google permission"*: you tapped Cancel on Google's page; nothing changed. Connect again.
- *"That connection attempt expired or wasn't started here"*: start **Connect Gmail** again (each attempt works once, for ten minutes).
- *"Gmail can't be connected here yet"*: the builder still has to set up the Google sign-in for this stack (developer getting-started, "Gmail OAuth client").
- *"Google refused the grant"* on the Gmail account: Google no longer lets the app send. Waiting emails are kept; sign-in codes go from the Wedding domain meanwhile. Type the address and tap **Reconnect Gmail**; if it keeps happening, see the RUNBOOK ("Gmail grant refused").

### The daily budget and the email queue

**What it's for:** a Gmail account only lets so many people be emailed in a day. The **daily budget** is the most recipients the app will email through the Gmail account in any 24 hours (the default is 400; you can set 1 to 2000). Every email except a sign-in code is put in the **email queue** and handed over oldest first. On the Gmail account, once the budget is used up, the rest wait and go, in order, as the 24 hours roll on. **Sign-in codes always go at once**, even with the budget used up (they still count toward it). The Wedding domain has **no** daily budget: its emails go out as fast as Amazon SES allows. The queue is checked every 5 minutes.

**When to change it:** set it a little under what your Gmail account really allows (a free Gmail account allows about 500 recipients a day; Google Workspace allows more), so sign-in codes always have room. Lower it if Google starts refusing mail; raise it only if your account allows more. A change applies from the next check.

**Steps:** on **Settings → Email**, under **Daily budget**, type a whole number from 1 to 2000 and tap **Save the daily budget**. The change is in the **Settings history** (who, old and new). Under **Email queue** you see how many emails are waiting, since when, how many will go in the next 24 hours, when the queue is expected to be empty, and how much of the budget the last 24 hours used. These are counts only: never names or addresses.

**If something goes wrong**

- *"The daily budget is a whole number from 1 to 2000."*: nothing was changed; type a whole number in that range.
- *Emails wait and the "Expected empty" time is far away*: the budget is the limit. Raise it if your Gmail account allows, or switch the Sending Account to the Wedding domain: everything waiting goes out from there, with no budget.
- *"Google refused the grant, so the queue is held"*: Google no longer lets the app send from the Gmail account. Nothing is lost: waiting emails stay in the queue and go once Gmail is connected again (or switch to the Wedding domain).
- *The queue isn't emptying and none of this explains it*: ask the builder or a Tech Deputy to follow "The email queue isn't emptying" in the Runbook.

## Overriding a value (Super Admin Override)

**What it's for:** making your decision final where the families disagree. You override a value someone else set; from then on nobody else can change it, it shows **Set by the Super Admin** (with the date) wherever it appears, and its earlier value is kept in the history. It stays that way until you lift it. On these screens you can override whether a person holds **View ID Proofs** (and for which hotels), a Household Invitation, and a [Headcount](#overriding-a-headcount). Later parts of the app add more (approvals, bookings, Bearing Sides...).

**Who can do it:** only you. Override is not a Permission: it can't be given to anyone, and nobody else sees the button.

**Steps**

1. On the home screen tap **ID Proofs access** and find the person under **Staff directory**.
2. Tap **Override**. Choose **Not held**, **Held, all hotels** or **Held, chosen hotels** (then type the hotel identifiers, separated by commas). Add a reason if you like (up to 200 characters; only you ever see it). Tap **Save override**.
3. The change happens at once (the Grant history shows it as given or taken away by you) and the person shows **Set by the Super Admin**. An Admin can no longer give or take away their View ID Proofs.
4. To correct yourself, tap **Change**: it stays overridden. Your ordinary **Give access** and **Revoke** still work for you too, but only **Override** locks the value.

### Lifting an override

1. Find the person (marked **Set by the Super Admin**) and tap **Lift**, then **Confirm lift**.
2. The value stays exactly as it is; Admins can give or take it away again from their next tap.

### Overriding Invitations and Exclusions

**What it's for:** where the families disagree about who is asked to a Ceremony, your decision is final (ADR-022).

**Steps**

1. Open the Household. In **Invitations**, under a Ceremony, tap **Override**.
2. Add a reason if you like (only you see it), then **Set as Invited** or **Set as Not invited**. The change goes through the usual rules and is in the Household history; the row shows **Set by the Super Admin**, and Admins can no longer invite, end or bulk-change it (bulk skips it and lists it as overridden).
3. Tap **Lift override** to make it editable again (the value stays as it is).

An **Exclusion** (a Guest left out) or an **Individual Invitation** (a Guest invited alone) can be overridden too: today through the Overrides API (`POST /api/overrides` with kind `exclusion` or `individual_invitation` and target `<guest id>:<ceremony id>`), and lifted from the **Overrides** screen. While an Exclusion is overridden, nobody else can end the Household Invitation it belongs to. An override that breaks a rule (for example leaving out someone from a Ceremony the Household isn't invited to) is refused and changes nothing. Your everyday invites and ends follow the same rules as everyone's.

A Guest's **attendance** answer for a Ceremony can be overridden too, so that the Household can see it but not change it. There is no button for it yet: use the Overrides API (`POST /api/overrides` with kind `attendance`, target `<guest id>:<ceremony id>` and value `{"answer": "attending"}` or `{"answer": "not_attending"}`), and lift it from the **Overrides** screen. Their link says it was set by the family hosting.

### The Overrides screen and history

**What it's for:** your final words in one place. **Overrides** on the home screen lists every value overridden right now (what, which item, its value, since when, your reason) and the full history of overrides, changes and lifts, newest first.

**Steps**

1. On the home screen tap **Overrides**.
2. Under **Overridden now**, tap **Lift** on an item, add a note if you like, and tap **Confirm lift**. It works exactly as lifting from the screen where the value lives: the value stays as it is and becomes editable again.
3. Under **History**, pick a **Kind** to see only, say, View ID Proofs. Each entry shows what happened (Overridden, Changed, Lifted), the earlier and new value, your reason or note, and when.

Nobody else can open this screen or read your reasons; they only see **Set by the Super Admin** and the date on values they can already see.

**If something goes wrong**

- *"That person is already overridden. Change it instead."*: tap **Change**.
- *"That override was already lifted."*: you or another tab lifted it. Reload.
- *"Give at least one hotel identifier"*: you chose chosen hotels without typing any.
- *"That person is deactivated"*: reactivate them first if they should hold it.

### Invitation Quotas and the worst case

**What it's for:** how many Households (not people) each proposer may put forward. Each proposing Role (you, Admins, Inviters) has a **Default Quota**, 20 Households at first, so a new person has a Quota from the moment they're added. You can give one person their own Quota instead (a grandparent with a big circle gets 40, a cousin 5). Coordinators have no Quota. 0 means "may not propose" without deactivating them. What each person has used is on **Quota usage** (Home); proposals over a Quota are refused.

**The worst case** at the top of the section is every active proposer's Quota added up, times the Household Size Cap: the most Guests these rules allow. Give that ceiling to venues and caterers.

**Steps**

1. On **Settings**, under **Invitation Quotas**, change the three Default Quotas and tap **Save Default Quotas**. Everyone without their own Quota gets the new number at once.
2. To find someone, type part of their name in **Search by name** or pick a **Role**. Each person shows their Quota and whether it's *their own* or their Role's default.
3. Tap **Set Quota** under a person, type their own Quota (0 to 1000) and tap **Save Quota**.
4. To put them back on their Role's Default Quota, tap **Use Role default**.
5. Every change is in the **Settings history**, with the person it concerns.

Only you see anyone's Quota. Admins and Inviters see their own on My access; nobody sees anyone else's.

**If something goes wrong**

- *"A Quota must be a whole number from 0 to 1000."*: nothing was saved.
- *"Coordinators have no Quota."*: Coordinators don't propose Households. Change their Role first if they should.
- *You lowered a Quota below what someone has already proposed*: allowed. Nothing is removed; they just can't propose more.
- *Someone changed Role*: their own Quota stays with them between proposing Roles; without one they take the new Role's Default Quota. Moved to Coordinator, they have none (their own Quota is kept, uncounted, in case they move back).

## The Setup Panel and Ceremonies

**What it's for:** one place for the wedding's setup. Its first section is **Ceremonies**: each event (Haldi, Muhurtham, Reception…) with its **Ceremony Kind**, city, date, start time and venue. You can add a Ceremony and start inviting to it before its date is known: it shows as **Date to be announced** and *Venue to be announced* until a Schedule Change sets them. More sections (Places, Hotels, Vendors…) appear here as later parts of the app arrive.

**Who can do it:** you, and anyone you grant **Manage Setup** (on People, Grant a Permission). Every staff person can *see* the Ceremonies, read-only, from **Ceremonies** on their home screen. Nobody can type a date, time, venue or city into a Ceremony: those change only through a Schedule Change, which only you confirm.

**Steps**

1. On the home screen tap **Setup**. The top card shows **C**, the first Ceremony's date (or *Date to be announced* while none has a date), and how many Ceremonies still have no date. The **Ceremonies** screen shows the same at its top. Below it are the sections.

   **What C is:** the earliest date among the Ceremonies that have one. A Ceremony still *Date to be announced* never holds C back, and a removed one doesn't count. C appears as soon as you confirm the first Schedule Change that gives a Ceremony a date, and moves whenever a confirmed change makes another Ceremony the earliest (or clears the earliest date). Everything counted from C moves with it: every Guest's **Age Group** is worked out as of C (as of today while there is no C), so a Guest who turns 18 before the new C shows as an Adult on the next screen, with nothing re-entered.
2. Tap **Ceremonies**, then **Add a Ceremony**. Type its name, choose its Kind (**Marriage**, including pre-wedding rituals such as Haldi and Mehendi, or **Reception & Party**) and tap **Add Ceremony**. Its city comes from the Kind (Bengaluru or Puducherry).
3. To rename it or change its Kind, open it and tap **Edit name and Kind**. Changing the Kind never moves the Ceremony: if the new Kind usually sits in another city, the screen says so; propose a Schedule Change if it should move.

**If something goes wrong**

- *"A name must be 1 to 80 characters."*: type a shorter (or any) name.
- *"The date, time, venue and city change only through a Schedule Change."*: by design.
- *A staff person can't see Setup*: they need Manage Setup. Everyone sees the Ceremonies list itself.
- *C or an Age Group didn't change after a Schedule Change*: the change is only applied once you confirm it; check **Schedule Changes** for one still waiting. C is the *earliest* dated Ceremony, so moving a later Ceremony doesn't move C.

### How Guests see a Ceremony

**What it's for:** Guests read each Ceremony in their own language (English, Kannada, Tamil or Hindi): its name, its date and start time written the way that language writes dates (in Hindi, for example, *रविवार, 14 फ़रवरी 2027*), the venue and the city, or **Date to be announced** and **Venue to be announced** while those aren't fixed. The Guest pages that show it arrive with Spec 4.3; this part makes sure they all show a Ceremony the same way.

**What happens by itself:** when you or a Manage Setup holder add or rename a Ceremony, its name is translated into Kannada, Tamil and Hindi once, from the name alone (never with any Guest's details). Venues and cities are place names and are never translated. Your screens stay in English.

**Correcting a translation:** if a Ceremony's name reads wrongly in a language, anyone with **Edit Translations** opens **Translations**, picks **Show: Ceremony names**, opens the name and types the right wording (see *Correcting a translation* below). A correction always wins: it stays even if the Ceremony is renamed (it is then marked *English changed since correction* so someone checks it still fits) and even if the name is later machine-translated again. The two *to be announced* labels are corrected the same way under **Show: Guest page text**.

**If something goes wrong:** *Guests see the English name*: the translation was waiting when the name was saved; open it on **Translations** and tap **Translate again**, or leave it for the next update of the app.

### Ceremony Kinds and their default cities

**What it's for:** every Ceremony belongs to a **Kind**: **Marriage** (default city Bengaluru) or **Reception & Party** (default Puducherry). A new Ceremony starts in its Kind's default city. If the families move where receptions usually happen, change the default here.

**Who can do it:** only you (the `set_ceremony_kind_city` Permission, which can't be granted). Manage Setup holders see the Kinds but can't change them.

**Steps:** **Setup** → **Ceremony Kinds** → **Change default city** under the Kind. Pick a suggested city or type a new one, then **Save**. The **History** below lists every change: the old and new city, who and when.

**What it does not do:** it never moves a Ceremony that already exists. Only Ceremonies added afterwards start in the new city. To move an existing Ceremony, make a Schedule Change.

**If something goes wrong:** *"A city must be 1 to 60 characters."*: type a shorter name. *You meant to move existing Ceremonies*: change each one with a Schedule Change.

### The Help Number

**What it's for:** the name and phone number Guests call when they can't get in: shown in their language on "This link doesn't work" pages (*Can't get in? Call <name> on <number>*, the number tap-to-call), on the Card QR page and in every Auto-Reply. One for the whole wedding.

**Who can do it:** you, and anyone you grant **Manage Setup**. Every change is in **Settings** → history (*Help Number name*, *Help Number phone*: old, new, who and when).

**Steps:** **Setup** → **Help Number**: type the **Name** and **Phone number** (any usual form; it's stored as `+91…`) and tap **Save**, or **Clear** to show none. Production starts with none, so set it before the first Invitations go out.

**If something goes wrong:** *"That phone number can't be used…"*: type 10 digits, or `+` and the country code. *"Give both a name and a phone number, or press Clear."*: both are needed.

### The Card QR for the printer

**What it's for:** the one QR code printed on every card, with its address under it (`thedjwedding.com/card`), for the card designer. Needed when the cards go to the printer, before C − 65.

**Who can do it:** you, and anyone you grant **Manage Setup**.

**Steps:** in the production app, **Setup** → **Card QR** → **Download SVG** and **Download PNG** (1200 px); send both, with the address shown under **Print under the code**, to the designer. Scan the printed proof with a phone before printing them all: it must open the Card QR page. A yellow **TEST** mark means you're on staging: never print that code. The address can't change once cards are printed.

**If something goes wrong:** *the proof doesn't scan*: the white border was cropped or the code is too small (keep it at least 2 cm wide); download again. *It opens the test site*: download again from production.

### Places, and granting Manage Setup for Availability

**What it's for:** the Setup Panel's Availability sections (Places now; Gateways, Hotels and Room Types, Travel Options, Vendors and Vehicle Types as they arrive) are kept by people holding **Manage Setup**, which no Role has by default. Give it to the one or two Admins who set up each city. Every Admin already holds **Manage Bookings**, which is enough to search, add and pin Places and to work the **Unpinned queue**, so booking is never blocked on setup.

**Who can do it:** you (you hold every Permission). **Merging** two Places needs Manage Setup, so an Admin without it asks you or a setup Admin.

**Steps**

1. **People** → the Admin → **Grant a Permission** → **Manage Setup**. They then see **Setup** → **Places** (the full list, edit, pin, merge).
2. To use Places yourself: **Setup** → **Places** → **Add a place** (search, or **Can't find it** and type it), **Edit or pin** to pin by pasted link, search, or to merge a duplicate. See the Admin manual's *Places and the Unpinned queue* for each step.

**If something goes wrong:** *search says it isn't available*: the Google Maps key hasn't been entered yet (Getting started → Google Maps Platform); Places can still be typed. *An Admin sees only the Unpinned queue*: they hold Manage Bookings but not Manage Setup.

## Schedule Changes: confirming dates, times, venues and cities

**What it's for:** a Ceremony's **schedule** (date, start time, venue, city) changes only when you confirm a **Schedule Change**. A wrong date sent to hundreds of families can't be taken back, so you see exactly what will change, and how many Households it reaches, before it does.

**Who can do it:** only you confirm (the `confirm_schedule_change` Permission, which can't be granted). Every Admin, and anyone you gave Manage Setup, can *propose* one with a short reason.

**Confirming a proposal**

1. On the home screen tap **Schedule Changes**. **Waiting for you** lists proposals oldest first.
2. Tap **Check and confirm**. The confirm screen shows each field **Now** and **After**, with the changed rows highlighted, who proposed it and why, and its **reach**: how many Households were already sent an Invitation to this Ceremony. Until Invitations go out it says the change reaches no Household.
3. Tap **Confirm Schedule Change**. The Ceremony changes at once for everyone and the change is kept in its **Schedule history**. (Telling the Households who were already invited is a later part of the app, Spec 5.4.)

**Choosing a venue Place:** a proposal can carry a **venue Place** beside the venue text, so rides to the venue have a pin. On the confirm screen the **Venue place** row shows the Place now and after, with its city and where its pin came from (*Google pin*, *Hand pin* or *Unpinned*). It is applied only when you confirm, like every other field. When you make or propose a change, search under **Choose the venue on the map**, pick the venue (or tap **Can't find it** and type it), and the Place is added to the wedding's shared Places if it is new; **Remove the venue place** clears it. Guests still see the venue name only: the Place and its pin are for staff. Only a Place of kind *venue* or *hotel* can be a venue; any other kind is refused (*"Only a Place of kind venue or hotel can be a venue"*), so change the Place's kind first if it is wrong. If a Place was merged into another after it was proposed, confirming says *"That Place was merged into another"*: ask for a new proposal with the Place it became.

**Making your own change:** open the Ceremony and tap **Change the schedule**. Change what's needed (tick *Date to be announced* to postpone with no new date; tick *Venue to be announced* to clear the venue), add a reason if you like, and tap **Check and confirm**: you get the same confirm screen. If someone's proposal was waiting for that Ceremony, yours replaces it (it shows as **Superseded**).

**If something goes wrong**

- *"The number of Households this reaches has changed…"*: an Invitation went out while you were looking. The screen has refreshed; check the new number and confirm again.
- *"The schedule has changed since this was proposed…"*: the Ceremony was changed after the proposal was made, so confirming it could undo a newer decision. Make the change yourself, or ask for a new proposal.
- *"This change has already been decided."*: it was confirmed or replaced already.
- *"Something went wrong while confirming, so nothing changed."*: nothing was applied. Try again; if it keeps happening, ask a Tech Deputy to read the logs.

## Overriding a Headcount

**What it's for:** making your number the Vendor's number, so that no Admin can change it. **Who can do it:** only you.

1. Tap **Ceremonies**, the Ceremony, **Vendors and Headcounts**, then the Item.
2. Under **Headcount for the Vendor**, tap **Override**. Set the number and its Diet, Food Need and plate split, add a reason if you like (only you see it), and tap **Save override**. The Headcount is now finalized, even if it wasn't before.
3. It shows **Set by the Super Admin**. **Change override** corrects it; **Lift override** lets Admins change it again, keeping your number. The **Overrides** screen lists it too, with its history.

The Item's own **History** records the change with the note *Super Admin Override*, never your reason. Finalizing and changing numbers otherwise works as in the [Admin manual](admin.md#vendors-and-headcounts). If it says *That didn't work*, reload the page and check the number before trying again.

## Headcounts: letting the AI run outside India

**What it's for:** each Headcount has an AI suggestion beside it, worked out by a model in India from counts only (never names, Contacts, addresses or Health Notes). If India's model is unavailable you may let the same counts go to a model outside India. **Off** unless you switch it on. Bills are never affected: they never leave India.

**Who can:** only you. Admins see the rates on the same page but not this switch.

1. Open **Settings** → **Headcounts** (or **Rates behind Expected** on **Vendors and Headcounts**).
2. Under **AI suggestion**, tick **Allow a model outside India when India's is unavailable**. It saves at once, and the change is kept in the settings history. Untick to stop.

**If it goes wrong:** ticking it has no effect until a model outside India has also been set up (ask your Tech Deputy). Without one, you simply see *AI suggestion unavailable* when India's model is down.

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

### Who holds Edit Translations

You hold Edit Translations and Edit Legal Translations, as you hold every Permission. At the bottom of **Translations** you choose **who holds Edit Translations by default**: Admin, Inviter and Coordinator are ticked at first.

- **To take it from everyone in a Role**, untick the Role and tap **Save**. It applies on their next tap.
- **To take it from one person**: a Role's default can't be removed from just one person (as with Enter RSVPs). Untick their Role, then on **People** grant Edit Translations to each person of that Role who should keep it. If the one person had it by a grant, revoke that grant on People as usual.
- **Edit Legal Translations** is in no Role's default. Grant it on People to someone you trust with Privacy Notice and consent wording; a correction shows at once and asks nobody to agree again.

## Ceremony Assets and links

**What it's for:** each Ceremony has its own invitation, designed outside the app: a card (a PDF or an image), sometimes extra images, and a short video. Upload them here so everyone sends the same, current files, and so each has a permanent address you can paste into a message.

**Who can do it:** anyone holding **Manage Invitations** (every Admin, and you, the Super Admin, who hold every Permission) uploads. Inviters can see and copy; Coordinators see nothing.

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
- A finished asset can't be removed with **Remove**: **Retire** it, or delete its file for good (below).
- *"That file was deleted for good…"*: the Super Admin deleted that file. It can't be edited or restored; upload it again.
- *"Only a finished asset that isn't retired can be Shared by default"*: restore it, or wait for its upload to finish.

**Keeping assets right** (language, order, Shared by default, retire and restore)

Each asset has **Edit**, **Move up**, **Move down**, **Make Shared by default** and **Retire** buttons (you hold every Permission, so you have them all).

- **Language.** When you upload, or later under **Edit**, choose **English, Kannada, Tamil, Hindi** or **Any language**. A card in a language is offered to Households whose Preferred Language it is; an *Any language* card suits everyone. **Edit** also changes the **Label** and **Kind**. A Video stays an MP4, and a Card or Image can't become a Video.
- **Order.** **Move up** and **Move down** change where the asset sits in the list, and so where it is offered first.
- **Shared by default.** Tap **Make Shared by default** on the one asset for each language that the send screens should pre-select. Setting it on another asset in the same language and Ceremony takes the mark off the old one, and *Any language* counts as its own language. **Clear Shared by default** takes it off again. Only a finished, not retired asset can be Shared by default; changing an asset's language moves it out of the old language's default.
- **Replacing a card.** Upload the new card first (same language), tap **Make Shared by default** on it, then **Retire** the old one. New sends use the new card; messages already sent keep opening the old one, because a retired asset's address still works.
- **Retire and restore.** **Retire** hides an asset from every picker but keeps its address working, and moves it under **Retired**. **Restore** brings it back (it comes back without Shared by default). Retire is the normal way to take an asset away. You can't delete a file for good: only the Super Admin can, and only when a file must really disappear.
- **Uploaded before the latest schedule change.** When the Super Admin confirms a Schedule Change for a Ceremony (new date, time, venue or city), assets uploaded before it carry this flag. It is advice only: it blocks nothing. Upload the corrected card, retire the old one, then send the Ceremony Update.

**Deleting a file for good (only you).** **Delete file** is on every finished asset, and only for you: it needs the **Delete Ceremony Asset Files** Permission, which can't be granted to anyone. Use it only when a file must really disappear: a card uploaded with the wrong date or wrong names, or one that shows something it shouldn't. Otherwise **Retire** it.

1. Open the Ceremony, find the asset (retired ones are under **Retired**) and tap **Delete file**.
2. Read the warning: *any link already sent stops working within the hour* (copies cached by the network expire within an hour), and this can't be undone. Tap **Delete for good**, or **Keep it**.
3. The asset stays in the list as **File deleted**, with no preview or address. It can't be edited or restored: upload a corrected file as a new asset and send the Ceremony Update.

If it says *You don't have permission*, you are not signed in as the Super Admin. Guests who open an old link after the hour see a "not found" page.

### Photo album and live stream links

**What it's for:** each Ceremony's **Assets & links** section holds its **External Links**: one **Photo album** link and one **Live stream** link. You hold every Permission, so you can set, change and clear them, as any Admin (**Manage Invitations**) can; Inviters see them read-only with a copy button, Coordinators not at all.

**Steps:** tap **Ceremonies**, open the Ceremony, paste the full `https://` address into **Photo album link** or **Live stream link** and tap **Set**. **Clear** removes it. A new address of the same kind replaces the old one; the screen shows who set it.

**Good to know:** the app stores a link and never opens, previews or checks it, and never writes it into a log. Any address starting `https://` is accepted, whatever the site.

**If something goes wrong:** *"Use a full address that starts with https://…"*: the address was `http://`, relative, or over 2,000 characters. *Guests say the link doesn't open*: open it yourself on a phone; fix the album or stream's sharing setting, or paste a new address.

