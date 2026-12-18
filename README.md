# Weekly Report Bot

Slack bot that collects weekly reports from CRC subteams. It posts a thread per
subteam, nudges people before the deadline, and @-mentions whoever has not
submitted.

Everything it does comes from a **16-week plan stored in DynamoDB**. Holidays,
moved deadlines, skipped weeks and manual edits are all just rows in that table,
so there are only 8 fixed AWS schedules and the bot is silent out of semester by
construction. Design rationale: [REDESIGN.md](REDESIGN.md). Current state and
open items: [HANDOFF.md](HANDOFF.md).

* **Channel** — `#tasks-weekly-report` (`C03UYNDBUPQ`)
* **Test channel** — `#bot-test` (`C08AMHKSB1P`)
* **Dashboard** — https://cornell-university-combat-robotics.github.io/Weekly-Report-Bot/
* **Guide for leads** (non-technical, how to use the dashboard) — [docs/README.md](docs/README.md)
* **Guide for maintainers** (how it works, debugging, change recipes) — [MAINTAINING.md](MAINTAINING.md)
* **API** — `https://th8ci5pa87.execute-api.us-east-1.amazonaws.com`

---

## For club members: how to submit

1. Find your subteam's thread in `#tasks-weekly-report` — `WEEK 5 Autonomous
   thread for Weekly Report. DUE AT 11:59 PM ON SUNDAY.`
2. **Reply in that thread** with your report as an **uploaded file**.

That is the whole protocol, but the checker is literal about all three parts:

| Requirement | Why it matters |
|---|---|
| **In-thread reply** | A file posted as a normal channel message is never looked at. |
| **An uploaded file** | A Google Drive / Docs **link does not count** — it is not a file. |
| **An accepted type** | `png`, `jpg`, `jpeg`, `pdf`, `heic`. Anything else (`gif`, `webp`, `docx`, `mp4`) does not count. |

`heic` is included so iPhone screenshots work. If you submit and still get
@-mentioned, it is almost always one of the three above.

You can reply under **any** thread in the channel and it still counts — the
checker scans the whole channel over the submission window, not just your
subteam's thread.

---

## The schedule

Weeks are Mon–Sun and numbered 1–16. Week 1 starts the week instruction begins.

| Mode | Thread posts | Reminders | Ping | Due |
|---|---|---|---|---|
| `NORMAL` | preceding **Fri 19:00** | Sun 18:00, 21:00 | Sun 23:00 | Sun 23:59 |
| `FRIDAY` / `TUESDAY` / … | that day **08:00** | that day 18:00, 21:00 | that day 23:00 | that day 23:59 |
| `SKIP` | — | — | — | — |

Break handling is derived, never hardcoded to holiday names: if a week's Sunday
falls inside a break, the deadline moves to the **last in-session weekday** of
that week and the thread goes up 08:00 that morning instead of the night before.
A week with no in-session weekday is skipped but keeps its number.

Fall 2026 for example: week 7 is `FRIDAY` (Oct 9, fall break) and week 14 is
`TUESDAY` (Nov 24, Thanksgiving). Spring semesters additionally get one `SKIP`
week for spring break.

---

## Who does what

| Lambda | Runs | Does |
|---|---|---|
| `planner.py` | Aug 1 & Jan 1, 09:00 | Parses the Cornell registrar calendar, writes the 16-week plan |
| `refresher.py` | Thursdays 03:00 | Pulls Slack IDs from the member sheet into weeks posting in the next 5 days |
| `dispatcher.py` | Daily 08, 18, 19, 21, 23 | Acts on whatever the plan says is due in the current hour |
| `api.py` | on request | Backs the dashboard: `GET /plan`, `POST /plan/week`, `POST /plan/reset`, `POST /roster/refresh`, `POST /bot/pause` |

Out of semester every dispatcher run is a no-op, because no plan row matches.

---

## For officers: the roster

The roster comes from the **Member Info workbook**, read fresh every Thursday.

**Which tab is used.** A tab named exactly `Fall 2026` / `Spring 2027` wins. If
no such tab exists, the **leftmost tab** is used and the week is flagged
`roster_is_fallback: true` in the dashboard. Fa26 has been running off the tab
still named `Spring 2026`, which is why the dashboard shows it as a fallback.

**Which subteams get threads.** Every subteam in the sheet **except** those in
`EXCLUDE_SUBTEAMS` (currently just `On Leave`). This is deliberately an
*exclude* list, not an allow list — see the warning below.

**Required columns**, found by name anywhere in the sheet (the header row is
located by scanning, so a title row above it is fine):

* Slack ID — accepts `Slack ID`, `SlackID`, `slack_id`, `slack`
* Subteam — accepts `Subteam`, `Team`, `sub team`, `sub-team`

Bare IDs (`U047QD6FGD9`) and pre-wrapped mentions (`<@U047QD6FGD9>`) both work.

> ### ⚠️ Never reintroduce an allowlist
>
> `SUBTEAMS` (allowlist) still exists but must stay **empty**. When it was set,
> renaming a subteam silently dropped everyone whose label no longer matched,
> while the run still reported success. This happened twice in Fa26:
> `Kinetic/Sportsman/Infinity` → `Circle/Rectangle/Triangle/Meche` →
> `Polaris/Zenith/Horizon`. The second time, **21 of 39 members got no thread**
> and nobody noticed until a human read the channel.
>
> Renaming a subteam in the sheet now requires no code or config change at all.

---

## Common tasks

### Change the roster
Edit the sheet, then either wait for the Thursday 03:00 run or press
**Update members from sheet** on the dashboard (enter the passphrase first). The
button re-reads the sheet and refreshes every thread not yet posted this
semester, except weeks whose roster was hand-edited. It reports the member count
per subteam and the tab it read. If the roster suddenly shrinks by more than 25%
the refresher refuses and the dashboard asks before applying it anyway.

From the command line:

```bash
aws lambda invoke --function-name WeeklyReportLambdaCdkStack-RefresherLambda2A971BCE-HrPPUnpVOp5i \
  --cli-binary-format raw-in-base64-out --payload '{"dry_run": true}' /dev/stdout
```

Check the subteam list it reports, then re-run without `dry_run`. Add
`"horizon_days": 14` if the next thread is more than 5 days out, otherwise it
will correctly find nothing to do.

### Move or skip a week
Use the dashboard and enter the passphrase. Times must land on one of the five
cron hours — **08:00, 18:00, 19:00, 21:00 or 23:00**. The API rejects any other
hour, because nothing wakes up then and the event could never fire.

### Turn the bot off or on
Enter the passphrase on the dashboard and press **Pause bot** / **Resume bot**.
While paused nothing is posted to Slack, and anything that falls due is dropped,
not sent on resume. Details: [docs/README.md](docs/README.md) section 6.

`POST /plan/reset` with `{"sem": "Fa26"}` clears all manual overrides for a
semester and lets the planner recompute it.

### Re-seed a semester
The planner only fires Aug 1 / Jan 1, so seed a new one by hand:

```bash
aws lambda invoke --function-name WeeklyReportLambdaCdkStack-PlannerLambdaB0DC4B6B-6868aAOySuwJ \
  --cli-binary-format raw-in-base64-out --payload '{"term":"Fa","year":2026}' /dev/stdout
```

Add `"dry_run": true` to see the computed plan without writing it. The planner
is idempotent and skips weeks marked `overridden`, so it will not stomp edits.

---

## Troubleshooting

### Only some subteams got a thread
The roster is missing those subteams. Almost always a rename in the sheet.
Compare the sheet's subteam labels against the week's stored roster:

```bash
aws dynamodb get-item \
  --table-name WeeklyReportLambdaCdkStack-WeeklyReportPlanTableDB0758FC-AXIUBDUPWAH1 \
  --key '{"sem":{"S":"Fa26"},"week":{"N":"3"}}'
```

Fix the sheet (or `EXCLUDE_SUBTEAMS`), re-run the refresher, and if the thread
has already posted, post the missing threads by hand in the same format — the
ping scans the channel, so manually posted threads still count.

### No thread at all
Check `rosters` on the week. If it is absent the dispatcher **raises** rather
than reporting a false success, so look for the error in the dispatcher's
CloudWatch logs.

### The ping @-ed everyone / nobody
* `posted_at` unset on the week → the ping **refuses to run** and logs
  `week N never posted; refusing to ping`. This is intentional: it stops a
  missed post from cascading into @-ing the whole roster about a thread that
  never existed.
* Someone submitted but was still pinged → check the file type and that the
  reply was in-thread. See the members' table above.

### The refresher errored with "REFUSING to write"
The roster shrank more than 25% against the previous week. That is the guard
doing its job — check for a rename or a half-edited sheet first. If the drop is
genuine (people actually left), re-run with `{"force": true}`.

### Nothing happened and nothing said why
There is **no alerting** — no CloudWatch alarm, no DLQ. Failures are visible
only in CloudWatch Logs. This is the largest known gap; see HANDOFF.

---

## Testing

Unit tests, no network:

```bash
python3 -m pytest lambda -q
```

**End-to-end, against real Slack.** `scripts/smoke_slack.py` drives the deployed
dispatcher using a scratch `week 99` row and an `event["channel"]` override, so
it never touches the real channel and never disturbs the real plan:

```bash
# full cycle on a real clock: post now, remind at +2 and +5, ping at +10
python3 scripts/smoke_slack.py timed --channel C08AMHKSB1P --user U047QD6FGD9

# individual steps
python3 scripts/smoke_slack.py seed|post|remind|ping|cleanup --channel … --user …

# re-check only the ping against a thread already in the channel (1 message)
python3 scripts/smoke_slack.py replay-ping --channel C08AMHKSB1P --user U047QD6FGD9
```

Reply in-thread with a file between post and ping to exercise the "everyone
submitted" branch. Cleanup runs in a `finally`, so a crash still removes the
scratch row. **Week 0 cannot be used for tests** — it is the planner's metadata
row and is filtered out everywhere; that is why the harness uses 99.

---

## Deploy

```bash
npm install                # first time
npm run build:lambda       # assembles build/lambda/ with deps for Python 3.11
npm run build              # tsc
npx cdk diff               # always read this first
npx cdk deploy
```

`npm run build` triggers `build:lambda` automatically via `prebuild`. Run `cdk`
commands **from the repo root** — it resolves `cdk.json` from the current
directory and otherwise fails with `--app is required`.

### `.env` in the repo root

```
SLACK_TOKEN=xoxb-…
SLACK_CHANNEL=tasks-weekly-report
SLACK_CHANNEL_ID=C03UYNDBUPQ       # ID, not name — history/members APIs need it
MEMBER_SHEET_ID=…                  # the /d/<ID>/ part of the sheet URL
MEMBER_SHEET_GRID=…                # only used on the public-CSV path
SUBTEAMS=                          # leave EMPTY — see the warning above
EXCLUDE_SUBTEAMS=On Leave          # labels that are statuses, not subteams
GOOGLE_SA_SECRET=weekly-report/google-service-account
EDIT_PASSPHRASE=…                  # gates dashboard edits
PAGES_ORIGIN=https://<org>.github.io
```

`.env` is gitignored and is the only source of deployed configuration, so the
deployed config is **not reproducible from the repo alone**. Keep a copy
somewhere safe. If you ever edit a Lambda's environment in the console, the next
`cdk deploy` silently resets it to whatever `.env` says.

### The Google service account

The sheet is private, so it is read through the Sheets API. The key lives in
Secrets Manager and is fetched at runtime — never bundled:

```bash
aws secretsmanager create-secret --name weekly-report/google-service-account \
  --secret-string file://lambda/service_account.json
```

**Share the sheet (Viewer) with the service account's `client_email`.** A
private sheet it cannot see returns 403, not an empty roster.

### Secrets

Credentials are never committed or bundled. The CDK asset is built from
`build/lambda/`, which only ever receives the four handlers — so `.env` and
`service_account.json` cannot reach the package by construction.

---

## Safety guards

These exist because each one has already failed in production at least once:

| Guard | Prevents |
|---|---|
| `posted_at` stamped after a successful post | Sunday's ping @-ing the roster about a thread that was never posted |
| Post skipped if `posted_at` set | A re-fired cron double-posting every thread |
| Empty roster raises instead of returning 200 | A failed roster sync looking exactly like a successful run |
| Ping refuses an empty roster | Expanding "nobody has a roster" into "@ the entire channel" |
| `check_not_shrunk` (>25% drop) | A silent rename or half-edited sheet cutting the roster |
| `EXCLUDE_SUBTEAMS` instead of an allowlist | A renamed subteam dropping its members silently |

---

## Known gaps

* **No alerting.** No alarms, no DLQ. Failures live in CloudWatch Logs only.
* **`MEMBER_SHEET_TAB` does nothing.** `refresher.py` reads it, and even
  suggests it in a log message, but the CDK stack never passes it — so setting
  it in `.env` has no effect. Rename the sheet tab instead, or add it to the
  stack's refresher environment.
* **`GET /plan` is unauthenticated** and returns every member's Slack ID. The
  dashboard publishes the API URL. Accepted deliberately.
* **`npm test` passes vacuously** — the jest file is entirely commented out.
* **The cron hours are duplicated**, in `lib/…-stack.ts` and
  `lambda/test_dispatcher.py`. Changing one leaves the tests green.

See [HANDOFF.md](HANDOFF.md) for the full list and the reasoning behind each.

## Other commands

* `npx cdk diff` — compare against the deployed stack
* `npx cdk destroy` — tear down (the plan table is `RETAIN`, so it survives)
