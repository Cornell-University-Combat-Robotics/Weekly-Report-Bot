# Weekly Report Dashboard: guide for leads

**Dashboard:** https://cornell-university-combat-robotics.github.io/Weekly-Report-Bot/

This page shows what the Weekly Report bot will do for the whole semester, and lets
you change it. You do not need to touch code or AWS for any of it. All times are
Eastern.

## The 60-second version

| I want to... | Do this |
|---|---|
| See the schedule | Open the dashboard and pick the semester. |
| Skip or move a week | Type the passphrase, press **Edit** on that week. |
| Update who is on which subteam | Edit the member sheet, then press **Update members from sheet**. |
| Turn the whole bot off or on | Type the passphrase, press **Pause bot** / **Resume bot**. See [section 6](#6-turning-the-bot-off-and-on). |
| Check a new semester was created | Look on **Aug 1** (fall) or **Jan 1** (spring). See [section 5](#5-how-next-semesters-schedule-is-made). |

Anyone can *look* at the dashboard. Only people with the passphrase can *change*
anything.

---

## 1. What the bot does each week

The bot posts in `#tasks-weekly-report`. In a normal week:

| When | What happens |
|---|---|
| **Friday 7:00 PM** | One thread per subteam is posted, tagging every member. |
| **Sunday 6:00 PM** and **9:00 PM** | "Weekly Report is DUE TONIGHT" reminders. |
| **Sunday 11:00 PM** | The bot @-mentions everyone who has not submitted. |
| **Sunday 11:59 PM** | Deadline. |

**Break weeks.** If the Sunday deadline would land inside a break, the deadline
moves to the last day of that week with classes. The thread posts at **8:00 AM that
day** instead, and the reminders and ping follow the same evening. Example, Fall
2026: Fall Break starts Saturday Oct 10, so week 7 is due **Friday Oct 9**. Week 14
is due **Tuesday Nov 24** because of Thanksgiving. A week with no classes at all
(spring break) is skipped and no reports are collected.

**What counts as submitted.** A member must **reply inside their subteam's thread**
with an **uploaded file** (png, jpg, jpeg, pdf or heic). A file posted as a normal
channel message, or a reply with only text, is not counted, and that person will be
@-mentioned at 11 PM.

Outside the semester the bot does nothing.

---

## 2. Reading the page

The box at the top shows the dates the bot is using: first day of classes, last day,
and the no-class periods. **Compare these with Cornell's calendar.** Everything else
is built from them.

Each row is one week:

| Column | Meaning |
|---|---|
| **Wk** | Week number, 1 to 16. A skipped week keeps its number. |
| **Mode** | *Normal* = due Sunday. *Monday...Friday* = due that day (a break week). *Skip* = nothing this week. |
| **Thread posts** | When the subteam threads go up. |
| **Reminders / Ping / Due** | The two reminders, the "who hasn't submitted" ping, and the deadline. |
| **Status** | *upcoming* (can still be changed), *posted* (threads are up), *missed* (the post time passed and the threads never went up, either because the bot was paused or because something failed; if it was not paused, tell the tech contact), *skipped*. |
| **Roster** | How many people and subteams will get this week's threads, and which sheet tab they came from. |

Small tags:
* **edited**: someone changed this week by hand. The automatic planner will never overwrite it.
* **stale**: the roster came from an *earlier semester's* sheet tab because no tab has this semester's exact name. See [section 4](#4-updating-members-and-subteams).

---

## 3. Changing the schedule

1. Type the **passphrase** in the box at the top right. The Edit buttons switch on.
   (Ask the tech contact below for the passphrase. Do not post it in Slack.)
2. Press **Edit** on the week.
3. Change what you need and press **Save**. The row updates and gets an **edited** tag.

You can edit only **upcoming** weeks. Once threads are posted the button is
greyed out, because editing cannot un-send a message.

| Field | What it does |
|---|---|
| **Mode** | Picks the shape of the week and refills all the standard times for it. *Skip* cancels the week. |
| **Thread posts on** | Date and hour the threads go up. |
| **Due** | The deadline. Moving the due *date* also moves the reminders and ping to that day, keeping their hours. |
| **Reminders and ping** | Three drop-downs: first reminder, second reminder, ping. Leave on "unchanged" to keep them. |

### Rules the page enforces
* **Only five times exist:** 8:00 AM, 6:00 PM, 7:00 PM, 9:00 PM and 11:00 PM. The bot wakes up only at those hours, so any other time would save and then never happen. The drop-downs only offer these five.
* **Change the mode on its own.** If you change the mode, save, and only then adjust individual times in a second save. The page stops you from doing both at once.
* **Only the day of "Due" matters to members.** The thread always says "DUE AT 11:59 PM ON <weekday>", whatever time you type. The ping is what actually fires, at the ping hour.
* Keep the order sensible: thread, then reminders, then ping, then due.

### Common jobs
* **Skip a week** (e.g. a club event): Edit, set Mode to *Skip*, Save.
* **Move a deadline to Monday:** Edit, set Mode to *Monday*, Save. All times refill.
* **Remind later:** Edit, pick a different hour in the reminder drop-down, Save.
* **Bring back a skipped week:** Edit, set Mode to *Normal* (or the right break day), Save. The standard times refill.
* **Undo a time change:** Edit again and put the times back by hand. If a week ends up in a mess, the tech contact can clear all edits for the semester.

---

## 4. Updating members and subteams

The bot reads people from the **Member Info Google Sheet**. The page never edits
the sheet; you edit the sheet and then tell the bot to re-read it.

1. **Edit the sheet** (add people, move someone to another subteam, rename a subteam).
2. Type the passphrase on the dashboard.
3. Press **Update members from sheet**.
4. Read the green message. It lists the member count per subteam and the weeks updated.

The button refreshes every thread that has **not been posted yet** (about the next
four months). Weeks already posted are not touched. Even without the button the bot
re-reads the sheet by itself every **Thursday at about 3 AM**, so press it only when
you want a change picked up sooner, such as right before a Friday thread.

### What the sheet must look like
* **A tab named exactly for the semester:** `Fall 2027`, `Spring 2028`, and so on. If there is no such tab the bot uses the leftmost tab and marks the weeks **stale**.
* **Two columns**, found by name anywhere in the sheet: **Slack ID** and **Subteam**.
* Everyone gets a thread for whatever subteam name is in the sheet, so **renaming a subteam needs no other change.** The one exception is the label `On Leave`, which is treated as a status and gets no thread.

### What the messages mean

| You see | Meaning and what to do |
|---|---|
| **Updated 40 members (TL 5, Polaris 12, ...)** | Done. Check the subteam names and counts look right. |
| **Nothing to update** | Every remaining week is already posted, so there is nothing to refresh. |
| **The sheet produced no members** | The tab is empty or the columns were not found. Nothing was changed. |
| **Warning: that tab is from an earlier term** | There is no tab with this semester's name. Rename or add it, then press again. |
| **A pop-up: "roster fell from 40 to 19..."** | The bot noticed the list shrank by more than a quarter. This usually means a half-edited sheet or a typo in a subteam name. Press **Cancel** and check the sheet. Press **OK** only if that many people really did leave. |
| **Could not update members: 403...** | The sheet is not shared with the bot. Tell the tech contact. |

**If someone was missing from a thread that already posted:** fix the sheet, then post their thread by hand in the same format (`WEEK 5 <subteam> thread for Weekly Report. DUE AT 11:59 PM ON SUNDAY.`). The 11 PM check scans the channel, so a thread posted by hand still counts.

---

## 5. How next semester's schedule is made

Nobody builds it by hand. Twice a year the bot builds a whole semester by itself:

| It runs on | It builds |
|---|---|
| **Aug 1, 9:00 AM** | The fall semester |
| **Jan 1, 9:00 AM** | The spring semester |

What it does:

1. Downloads **Cornell's official academic calendar** (the registrar's PDF).
2. Reads three things from it: the **first day of instruction**, the **no-class days** (Labor Day, breaks, Thanksgiving, spring break), and the **last day of instruction**.
3. Lays out **16 weeks, Monday to Sunday**, starting with the week classes begin. Week 16 falls in the study and exam period and still counts.
4. Decides each week by one rule:
   * Classes on at least one weekday, Sunday not in a break: **normal**, due Sunday.
   * Sunday falls inside a break: due the **last class day of that week**.
   * No classes the whole week: **skipped**. The number is kept.
5. Saves the plan. It appears on the dashboard within seconds. It **never overwrites a week you edited.**

### What you should do each semester

| When | Check |
|---|---|
| **Aug 1 / Jan 1, after 9 AM** | Open the dashboard and pick the new semester (`Fa27`, `Sp28`...). You should see **16 weeks**. Compare the dates in the top box with Cornell's calendar. |
| **If it says "No plan stored"** | The bot could not build it. **Tell the tech contact the same day.** Until it exists there are no threads, no reminders and no pings, and nothing will warn you. |
| **Before the first Friday of classes** | Make the new sheet tab (`Fall 2027`) and press **Update members from sheet**. |
| **Any time dates look wrong** | Fix the affected weeks with **Edit**. They are then protected. |

### Heads-up for fall 2027
Spring 2027 is already covered. Fall 2027 depends on **Cornell having published its
2027-2028 calendar by Aug 1, 2027**. When this guide was written (October 2026) the
registrar's file listed only 2026-2027 and the bot has no built-in dates beyond
Spring 2027. If the file still lacks fall 2027 on Aug 1, the bot cannot make the
plan, and the tech contact will need to add the dates. So **do check on Aug 1.**

---

## 6. Turning the bot off and on

The coloured bar at the top of the dashboard shows whether the bot is running.

| The bar says | Meaning |
|---|---|
| **The bot is ON** (green) | Threads, reminders and pings go out at the times in the table. |
| **The bot is PAUSED** (red) | Nothing is posted to Slack. The bar shows when it was paused. |

To change it:

1. Type the **passphrase** in the box at the top right.
2. Press **Pause bot** (and confirm), or **Resume bot**.

It takes effect immediately and stays that way until someone presses the button
again. There is no timer, and the bot does **not** turn itself back on for a new
semester.

What pausing does and does not do:

* It stops **everything the bot sends**: threads, reminders and the 11 PM ping, for every semester.
* **Anything due while paused is dropped, not sent later.** If a thread's post time passes while the bot is paused, that week shows **missed**. If you resume before its deadline, the "due tonight" reminders still go out but the 11 PM ping of non-submitters does not. So after resuming, either post that week's threads by hand, or set the week to **Skip** if you do not want reports for it.
* If you pause *after* a week's threads are up and resume before the deadline, the remaining reminders and ping for that week go out as normal.
* The schedule, your edits and the member list are untouched. The Thursday sheet re-read and the Aug 1 / Jan 1 schedule build still run while paused.
* You can still edit weeks and press **Update members from sheet** while paused.

**Pause or skip?** To drop one week (a club event, a competition), use **Edit →
Skip** on that week ([section 3](#3-changing-the-schedule)). Use **Pause** when
you want the bot silent until further notice.

Leaving the bot paused does not save a meaningful amount of money; see the next
section.

---

## 7. Paying for AWS

The bot runs on Amazon Web Services (AWS), which bills the owner of the AWS
account every month. **If the bill is not paid, AWS suspends the account and the
bot and this dashboard stop working.**

**AWS account owner / who pays:** _(add name, and which card or account is billed)_

What it costs:

* The bot is very small: it wakes up a handful of times a day and stores a few dozen rows. The expected bill is **under $1 a month**. The one fixed charge is about $0.40 a month for storing the Google sheet key; everything else is usage-based and normally rounds to a few cents or falls inside AWS's free allowance.
* That figure is an estimate from AWS's published prices, not a measured bill. The real number is on the **Billing and Cost Management** page of the AWS console.
* Pausing the bot does not stop the bill. The fixed charge continues, and the bot still wakes up to check whether it is paused.

What the account owner should do:

| When | Do |
|---|---|
| **Once** | In the AWS console, open **Billing and Cost Management → Budgets** and create a monthly budget (for example $5) with an email alert. That way a surprise charge reaches a person. |
| **Every semester** | Open **Billing and Cost Management → Bills** and confirm the last few months were paid and look normal. |
| **When the card on file changes or expires** | Update it under **Billing and Cost Management → Payment preferences**. |
| **When officers change** | Hand the AWS account (login, payment method and the email address AWS sends bills to) to the next owner. The tech contact needs access too. |

If the bill is ever more than a few dollars, something is wrong. Tell the tech
contact.

---

## 8. What the page cannot do

Ask the tech contact for any of these:
* Create a semester that does not exist yet, or re-read Cornell's calendar.
* Clear all manual edits for a semester at once.
* Use times other than the five above.
* Change the Slack channel, the message wording, or the passphrase.
* Edit a week whose threads are already posted.

## 9. Quick troubleshooting

| Problem | Likely cause |
|---|---|
| Edit buttons are grey | The passphrase box is empty, or the week is already posted or missed. |
| "Could not load the plan" | The page cannot reach the bot. Wait a minute and press **Reload**; if it persists, tell the tech contact. |
| A subteam got no thread | The sheet label doesn't match what you expect. Fix the sheet and press **Update members from sheet** *before* the thread's post time. |
| A person keeps getting @-mentioned though they submitted | They replied outside the thread, or sent a file type other than png, jpg, jpeg, pdf or heic. |
| Nothing was posted at all | Check the bar at the top: the bot may be **PAUSED**. Press **Resume bot**. |
| Status says **missed** | The post time passed but the threads never went up. If the bot was paused at that time, this is expected. Otherwise tell the tech contact. |

**Tech contact:** _(add name and Slack handle here)_
