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


## Enter RSVPs: rules and requests

**What it's for:** deciding who may fill in a whole RSVP on a Household's behalf (Enter RSVPs). By default nobody holds it; Admins and Inviters may ask, with a short reason, and you approve or decline. You can also make a whole Role hold it, and take it away again.

**Who can do it:** only you, the Super Admin.

**Steps**

1. On the home screen tap **Enter RSVPs requests**.
2. **A request:** under **Requests** you see who asked, their Role and why. Tap **Approve**: they can enter RSVPs on their next tap, and My access and the grant history say it came from a request, with their reason. Or add a note (optional) and tap **Decline**: nothing is granted and they see your note and may ask again later. Decided requests are under **Decided**.
3. **Who may ask:** under **Rules**, tick the Roles that may ask (Admin and Inviter at first) and add named people from other Roles. Untick or remove to stop new requests; a request already waiting stays in the queue.
4. **Holds it by default:** tick a Role to give Enter RSVPs to everyone with that Role at once. Unticking removes it from every one of them. A Role default can't be taken from one person alone: untick the Role, then grant it to the people who should keep it from the People screen.
5. **Taking it away from one person:** under **Who holds it**, tap **Revoke** on someone who was granted it or approved by request, add a note if you like and tap **Confirm revoke**. They can ask again.

**If something goes wrong**

- *"That request was already decided"*: you or another tab decided it. Reload.
- *Approve says "Their Role already has it"*: you made their Role a default holder after they asked. Nothing was granted and the request is still waiting; decline it with a note, or ignore it.
- *Approve says "That person is deactivated"*: reactivate them first, or decline.
- *Someone says they can't ask*: check **May ask for it** includes their Role or their name, and that they don't already hold it or have a request waiting.

## Error Alarms

**What it's for:** when something breaks and nobody reports it (a broken RSVP page on a Bulk send evening, invitations that never left), the app emails you within about 5 minutes. One topic per Environment sends every alarm: production's emails go to you and the Tech Deputies, staging's to you only. The emails come from Amazon ("ALARM: wedding-production-api-errors in Asia Pacific (Mumbai)") and carry no names or phone numbers, only what fired and which saved query to open.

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

1. In GitHub → Settings → Secrets and variables → Actions → **Variables**, add `ALARM_RECIPIENTS_PRODUCTION` (your address and each Tech Deputy's, separated by commas) and `ALARM_RECIPIENTS_STAGING` (your address). They are repository variables, outside the repo's files, so addresses are never committed; anyone with access to the repository's settings can read them. (They are variables, not secrets, because the deploy workflows may not use secrets.)
2. Deploy: push to `main` (staging) or run **Deploy production**. The deploy creates one subscription per address.
3. Each person opens the email "AWS Notification - Subscription Confirmation" and taps **Confirm subscription**. Until they do, they receive nothing. Check in AWS → SNS → Subscriptions that every address shows *Confirmed*.
4. To change who receives them, edit the variable and deploy again; anyone removed stops receiving alarms, anyone added confirms as above.

**If something goes wrong**

- *Nobody got an alarm email*: the address was never confirmed, or the variable is empty (a stack with no recipients still deploys, silently). Check SNS → Subscriptions for *Pending confirmation*, and look in spam for the AWS confirmation email.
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
