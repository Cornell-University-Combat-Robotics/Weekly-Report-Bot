# Maintaining the Weekly Report Bot

For whoever inherits this. After reading it you should be able to explain how the
system works, find out why it broke, and make the common changes without breaking
the parts that depend on each other.

Everything here was checked against the code in this repo. Where something is a
known weakness it says so, in [section 11](#11-known-gaps-and-traps). Read that
section before you trust the system with a semester.

| Document | For |
|---|---|
| **This file** | Understanding, debugging, changing the system |
| [README.md](README.md) | Day-to-day operation, deploy, `.env` |
| [docs/README.md](docs/README.md) | Non-technical leads using the dashboard |
| [HANDOFF.md](HANDOFF.md) | History: what broke during the rebuild and why decisions were made. Some open items there are now fixed; the code wins over it. |
| [REDESIGN.md](REDESIGN.md) | The original design. **Partly out of date**: it describes dashboard controls for correcting calendar dates that were never built. |

---

## Contents

1. [The mental model](#1-the-mental-model)
2. [Repo map](#2-repo-map)
3. [The data: one DynamoDB table](#3-the-data-one-dynamodb-table)
4. [The components](#4-the-components)
5. [Rules that must stay true](#5-rules-that-must-stay-true)
6. [Working locally](#6-working-locally)
7. [Configuration and deploy](#7-configuration-and-deploy)
8. [Operating it: logs, manual runs, fixing data](#8-operating-it)
9. [When it breaks: symptom to fix](#9-when-it-breaks)
10. [Changing it: recipes](#10-changing-it-recipes)
11. [Known gaps and traps](#11-known-gaps-and-traps)
12. [Maintenance calendar](#12-maintenance-calendar)

---

## 1. The mental model

**The bot has no schedule logic of its own.** A 16-week plan for each semester is
stored as rows in DynamoDB. Everything else reads those rows.

```
  Cornell PDF ─▶ PLANNER ──writes──▶ ┌─────────────────────┐ ◀──writes── REFRESHER ◀─ Google Sheet
  (Aug 1/Jan 1)                      │  DynamoDB plan table │             (Thu 03:00,
                                     │  one row per week    │              or button)
  Dashboard ──▶ API ──reads/writes─▶ └──────────┬──────────┘
  (GitHub Pages) (HTTP API)                      │ reads, stamps posted_at
                                                 ▼
                                          DISPATCHER ──▶ Slack
                                  (08, 18, 19, 21, 23 ET daily)
```

* **Planner** decides *what the semester looks like*.
* **Refresher** decides *who is on which subteam*.
* **Dispatcher** every day at five fixed hours asks one question: *does any week's
  stored timestamp fall in this hour of today?* If yes it posts, reminds or pings.
  If no (summer, a skipped week, an ordinary Tuesday) nothing happens. Silence
  outside the semester is structural, not a special case.
* **API + dashboard** let a human edit rows.

Why this shape: the old design had ~24 per-team schedules and a "governor" that
decided when to stop. Holidays were special cases. Now holidays, moved deadlines
and manual edits are all just different timestamps in rows, and there are only 8
fixed AWS schedules. If you want to change *when* something happens, you change
data (or the code that generates the data), never a schedule.

---

## 2. Repo map

```
lambda/                      Python source, one file per component (all deployed)
  planner.py                 calendar -> 16-week plan
  refresher.py               sheet -> rosters on upcoming weeks
  dispatcher.py              plan -> Slack
  api.py                     HTTP API behind the dashboard
  test_*.py                  unit tests, no network
  testdata_calendar_*.txt    real registrar PDF text, used as a test fixture
  requirements.txt           slack_sdk, pypdf, google-auth, requests
lib/weekly_report_lambda_cdk-stack.ts   The whole AWS stack (one file)
bin/weekly_report_lambda_cdk.ts         CDK entry point (one line of real code)
docs/index.html             The dashboard. One self-contained file, no build step.
docs/README.md              Guide for non-technical leads
scripts/build-lambda.sh     Assembles build/lambda/ (handlers + deps) for deploy
scripts/smoke_slack.py      End-to-end test against real Slack
.env                        All deployed config. Gitignored. See section 7.
```

Generated or ignored, don't edit: `build/`, `cdk.out/`, `node_modules/`, `bin/*.js`,
`lib/*.js`, `*.d.ts`.

Leftover that nothing references and is safe to delete: the `@aws-cdk/*` v1
packages in `package.json` (the stack imports only `aws-cdk-lib`).

> **Gotcha:** `.gitignore` contains `*.json`. A new JSON file will silently not be
> committed; use `git add -f`. The existing ones (`package.json`, `cdk.json`,
> `tsconfig.json`) were force-added.

---

## 3. The data: one DynamoDB table

Partition key `sem` (string, e.g. `Fa26`, `Sp27`), sort key `week` (number).
Pay-per-request, `RemovalPolicy.RETAIN` (survives `cdk destroy`).

### A week row (`week` 1 to 16)

| Field | Example | Written by | Meaning |
|---|---|---|---|
| `mode` | `NORMAL`, `FRIDAY`, `SKIP` | planner, api | Shape of the week. `MONDAY`..`FRIDAY` = deadline moved to that weekday. |
| `week_start` | `2026-10-05` | planner | The Monday. |
| `post_at` | `2026-10-09T08:00:00` | planner, api | When the per-subteam threads go up. |
| `remind_at` | `["2026-10-09T18:00:00", "2026-10-09T21:00:00"]` | planner, api | "Due tonight" nudges. |
| `ping_at` | `2026-10-09T23:00:00` | planner, api | @-mention whoever has not submitted. |
| `due` | `2026-10-09T23:59:00` | planner, api | Deadline. Shown to people; **never matched against a wake-up.** |
| `skip` | `false` | planner, api | |
| `overridden` | `true` | api | A human edited it. The planner will not overwrite it. |
| `rosters` | `{"TL": ["U01.."], ...}` | refresher, api | Subteam -> Slack user IDs. |
| `roster_updated_at`, `roster_tab`, `roster_is_fallback` | | refresher | Where the roster came from. `roster_is_fallback` = the exact-named tab was missing, so the leftmost tab was used. |
| `rosters_overridden` | `true` | api | A human edited the roster; the refresher will not touch this week. |
| `posted_at` | ISO with offset | dispatcher | **Set after the threads are posted.** Gates the ping and prevents double-posting. |
| `updated_at` | | api | |

All timestamps are **naive Eastern wall-clock strings** (`2026-10-09T08:00:00`,
no offset). `posted_at` is the exception and carries an offset.

### The meta row (`week` = 0)

`kind: "meta"`, `term`, `year`, `instruction_begins`, `last_instruction_day`,
`no_class` (list of `[start, end]`). Written by the planner so the dashboard can
show what dates the plan was built from. It is filtered out everywhere else
(`week >= 1`). Never use week 0 for test data; `scripts/smoke_slack.py` uses
week 99 for that reason.

### The settings item (`sem` = `SETTINGS`, `week` = 0)

`kind: "settings"`, `paused` (bool), `paused_at`, `updated_at`. This is the
dashboard's on/off switch (`dispatcher.SETTINGS_KEY`). It is bot-wide, not per
semester, and it is a separate item rather than a field on the meta row because
the planner rewrites the meta row on every run. The item does not exist until the
switch is first used; absent means running.

### Who owns what (so two writers do not fight)

* **Planner** owns the shape and the times, but skips `overridden` weeks and keeps `rosters`.
* **Refresher** owns `rosters*`, but skips `rosters_overridden` weeks.
* **Dispatcher** owns `posted_at` and nothing else.
* **API** can write anything in `EDITABLE_FIELDS` and flips `overridden`. It is the only writer of the settings item.

The planner's carry-over is incomplete, though: see the `posted_at` trap in section 11.

---

## 4. The components

### 4.1 Planner (`lambda/planner.py`)

* **Trigger:** EventBridge Scheduler, `cron(0 9 1 8 ? *)` and `cron(0 9 1 1 ? *)`, America/New_York.
* **Which semester:** `current_sem()`. July to December means `Fa<year>`, January to June means `Sp<year>`. So the Aug 1 run builds fall, the Jan 1 run builds spring.
* **Flow:** `fetch_calendar` -> `build_plan` -> `write_plan`.
  1. `fetch_calendar` downloads the registrar PDF (`CALENDAR_PDF_URL`), extracts text with `pypdf`, and `parse_calendar_text` pulls out *Instruction Begins*, no-class days, *Last Day of Instruction*. `_is_plausible` rejects a parse that drifted. **On any exception or implausible result it falls back to `FALLBACK_CALENDARS`, and raises `RuntimeError("No calendar for ...")` if there is no entry.**
  2. `classify_week` is the one rule that handles all holidays: no weekday in session -> `SKIP`; Sunday inside a break -> deadline moves to the last in-session weekday (mode named after that weekday); otherwise `NORMAL` with a Sunday deadline.
  3. `build_week` turns a mode into timestamps (the table below).
  4. `write_plan` is idempotent: it skips `overridden` weeks, keeps existing `rosters`, and writes everything else.
* **Manual run:** payload `{"term": "Fa", "year": 2026, "dry_run": true}`. `dry_run` returns the plan without writing.

| Mode | Thread | Reminders | Ping | Due |
|---|---|---|---|---|
| `NORMAL` | Friday 19:00 of that Mon-Sun week | Sun 18:00, 21:00 | Sun 23:00 | Sun 23:59 |
| `MONDAY`..`FRIDAY` | 08:00 on the deadline day | same day 18:00, 21:00 | same day 23:00 | same day 23:59 |
| `SKIP` | none | none | none | none |

The 16 weeks are always numbered 1 to 16 from the Monday of the instruction-start
week. Week 16 lands in the study/exam period and is deliberately still a reporting
week. A fully-off week keeps its number, so numbering never shifts.

### 4.2 Refresher (`lambda/refresher.py`)

* **Trigger:** Thursdays 03:00 ET (`cron(0 3 ? * 5 *)`; in this syntax 5 = Thursday), and the dashboard's **Update members** button (via `api.refresh_roster`).
* **Flow:** pick weeks whose `post_at` is within the horizon (`weeks_needing_rosters`, default 5 days; the button passes 120) -> read the sheet -> `build_rosters` -> shrink guard -> `update_item` on each target week.
* **Reading the sheet:** by Sheets API as a service account (key in Secrets Manager, name in `GOOGLE_SA_SECRET`). If `GOOGLE_SA_SECRET` is unset it falls back to the public CSV export, which only works for link-viewable sheets. The tab is chosen by `choose_tab`: exact `Fall 2026` / `Spring 2027`, else the **leftmost** tab (and `roster_is_fallback` is set).
* **Columns** are found by scanning for a header row containing a Slack-ID and a subteam column (`slack id`, `slackid`, `slack_id`, `slack` / `subteam`, `team`, `sub team`, `sub-team`). A title row above the header is fine. `<@U123>` and bare `U123` are both accepted.
* **Which subteams:** every subteam in the sheet except those in `EXCLUDE_SUBTEAMS` (default `On Leave`). `SUBTEAMS` (an allowlist) still exists. **Keep it empty**; see section 11.
* **Shrink guard:** if the new roster has more than 25% fewer people than the most recent already-populated week, it raises `RosterShrunk` (a `RuntimeError` subclass) instead of writing. Re-run with `{"force": true}` to override. The API recognises `errorType == "RosterShrunk"` and turns it into a 409 so the dashboard can ask.
* **Manual run:** `{"now": "2026-10-01T09:00:00", "horizon_days": 120, "dry_run": true, "force": false}`. A real run returns `weeks`, `members`, `subteams`, `tab`, `stale`.
* **It does nothing when no thread is due inside the horizon.** That is correct, not a bug, and it is why "I ran it and nothing changed" often means "raise `horizon_days`".

### 4.3 Dispatcher (`lambda/dispatcher.py`)

* **Trigger:** five schedules, daily at 08, 18, 19, 21 and 23 ET.
* **Core:** `find_actions(weeks, now)` returns each `(action, week)` where a stored timestamp has the **same date and same hour** as `now` (`_matches_now`). Weeks with `skip` are ignored. Several actions can fire in one run.
* **Pause switch:** when actions are due, the handler reads the settings item (`load_settings`). If `paused` is true it logs `PAUSED, skipping [...]` and returns before any Slack client exists. Skipped events are dropped: `posted_at` is not stamped, so the week reads as *missed* and its ping later refuses. The `remind` action has no `posted_at` gate, so reminders for such a week still fire after a resume. A paused dispatcher also ignores `dry_run` and the smoke test, so resume before running `scripts/smoke_slack.py`.
* **Actions:**
  * `post`: one message per subteam (`render_thread_messages`), TL first then alphabetical, then `mark_posted`. Does nothing if `posted_at` is already set. **Raises if the week has no rosters.**
  * `remind`: `render_reminder`.
  * `ping`: `ping_non_submitters`. Refuses if `posted_at` is unset or the roster is empty.
* **What counts as a submission:** a **reply inside the thread** (not a channel message) whose `files` include a `filetype` in `ACCEPTED_FILETYPES` (`png jpg jpeg pdf heic`), posted between `post_at` and now. It scans `conversations.history` then `conversations.replies`.
* **Manual run:** `{"now": "2026-10-09T19:00:00", "dry_run": true, "channel": "C08AMHKSB1P"}`. `dry_run` returns what it *would* run before any Slack client exists. `channel` overrides the configured channel, which is how the smoke test avoids the real one.
* **Slack scopes the token has:** `chat:write`, `chat:write.public`, `channels:history`, `groups:history`, `reactions:read`, `incoming-webhook`. It lacks `channels:read` and `groups:read`, so anything calling `conversations.members` fails with `missing_scope`.

### 4.4 API (`lambda/api.py`)

HTTP API (API Gateway v2) in front of one Lambda. Region `us-east-1`.

| Route | Auth | Does |
|---|---|---|
| `GET /plan?sem=Fa26` | none | Returns `{sem, meta, weeks, paused, paused_at}`. Includes Slack IDs. |
| `POST /plan/week` | passphrase in body | Edit one week: `{sem, week, fields, passphrase}`. |
| `POST /plan/reset` | passphrase in body | Clear overrides and re-run the planner for that semester. **Not exposed in the dashboard.** |
| `POST /roster/refresh` | passphrase in body | Invoke the refresher synchronously; body `{passphrase, force?}`. |
| `POST /bot/pause` | passphrase in body | Turn the bot off or on: `{passphrase, paused}`. `paused` must be a JSON boolean. Writes the settings item. |

* The passphrase is checked with `hmac.compare_digest` against `EDIT_PASSPHRASE`; if that variable is empty the API fails closed (500).
* `validate_fields` rejects unknown fields and bad timestamps, **and rejects any `post_at`, `remind_at` or `ping_at` whose hour is not in `dispatcher.CRON_HOURS`** (such a time would save and then never fire). `due` is exempt.
* `apply_mode_defaults` refills all times when `mode` changes and no explicit times are sent. If **any** explicit time is sent with a mode change, nothing is refilled (test `test_explicit_times_win_over_the_mode_defaults` pins this). That is why the dashboard refuses to send both.
* API Gateway cuts requests at 30 s. The roster button is synchronous, so a very slow sheet read shows as an error while the refresh may still finish.
* CORS is restricted to `PAGES_ORIGIN` (it falls back to `*` if that is unset).

### 4.5 Dashboard (`docs/index.html`)

One file of HTML, CSS and JavaScript. Served by GitHub Pages from `main` branch,
`/docs` folder (legacy Pages build). **It deploys when `main` changes; there is no
build step and no CI.**

* `API_BASE` is hard-coded near the top of the script (overridable with `window.API_BASE`). **If the HTTP API is ever recreated, its URL changes and this constant must be updated.**
* The five legal hours are hard-coded in two places in the HTML (`fPostHour` options, and `hourOptions()` for reminders and ping).
* Edit is disabled for weeks that are `posted` or `missed`, and for everything until the passphrase box has text.
* The coloured bar under the header is the on/off switch. It reads `paused` from `GET /plan` and posts to `/bot/pause`. It stays hidden until the API has answered, so a page that cannot reach the API never claims the bot is on.
* To test against a stub API without AWS: open the page with `window.API_BASE` set to your stub before the script runs. Pure-JS logic like the reminder rebuild in the editor's `close` handler is where bugs have lived.

### 4.6 The CDK stack (`lib/weekly_report_lambda_cdk-stack.ts`)

One stack, `WeeklyReportLambdaCdkStack`:

* the DynamoDB table
* four Python 3.11 Lambdas, all from the same `build/lambda` asset (logical IDs `PlannerLambda`, `RefresherLambda`, `DispatcherLambda`, `ApiLambda`)
* an `HttpApi` with the five routes
* one scheduler role plus 8 `CfnSchedule`s (2 planner, 1 refresher, 5 dispatcher)
* IAM: table read/write for each function, `secretsmanager:GetSecretValue` on the Google key for the refresher, `lambda:InvokeFunction` on the refresher for the API

All config comes from `.env` at **synth time** (`dotenv.config()`); see section 7.

---

## 5. Rules that must stay true

These are the places where one change needs several edits, or where the system
silently depends on a convention. Break one and nothing crashes; it just stops
working.

| Rule | Where it lives | If you break it |
|---|---|---|
| **The five hours `8, 18, 19, 21, 23`** | `dispatcher.CRON_HOURS` (canonical for Python), `dispatcherHours` in the stack, two lists in `docs/index.html` | A timestamp in another hour is valid and **never fires**. The stack and the HTML copies are hand-synced; nothing tests them against `CRON_HOURS`. |
| **Matching is `(date, hour)`, not exact time** | `dispatcher._matches_now` | A retry landing in a later hour matches nothing (no catch-up). |
| **The mode table exists twice** | `planner.build_week` and `api.apply_mode_defaults` | Dashboard "change mode" and the planner disagree. `test_mode_defaults_match_what_the_planner_would_have_produced` guards it; keep it passing. |
| **Timestamps are naive ET strings** | everywhere | Mixing in UTC or offsets shifts events by hours. `posted_at` is the one offset-aware field. |
| **`posted_at` gates the ping and blocks double-posting** | dispatcher | Without it, a missed Friday post becomes Sunday @-mentions about a thread nobody saw. |
| **Empty rosters raise, never post or ping** | dispatcher | A failed roster sync would look like success, or worse, @ the whole channel. There is deliberately no "fall back to channel members". |
| **Exclude list, not allowlist** | `EXCLUDE_SUBTEAMS` | A renamed subteam silently drops its members. This cost 21 of 39 people a thread in Fall 2026. |
| **Edited weeks are protected** | `overridden`, `rosters_overridden` | The planner or refresher overwrites a human's change. |
| **Paused means nothing reaches Slack** | `dispatcher.lambda_handler`, settings item | The switch is checked once, before the Slack client is created. Any new code path that posts to Slack must sit after that check. |
| **`week` 0 is metadata, 99 is the smoke test** | planner, `smoke_slack.py` | Using 0 for anything else collides with the meta row. |
| **Lambda runtime and wheel target agree** | `Runtime.PYTHON_3_11` in the stack, `RUNTIME_VERSION="3.11"` in `scripts/build-lambda.sh` | `ModuleNotFoundError` or a binary mismatch at runtime. |
| **Deploy builds from `build/lambda`, not `lambda/`** | stack + build script | Only the four handlers are copied in, so tests, fixtures and `service_account.json` can never reach AWS. Do not point the asset at `lambda/`. |

---

## 6. Working locally

### Setup and tests

```bash
npm install                           # CDK and TypeScript (Node, npm)
python3 -m pytest lambda -q           # all unit tests; no network, under a second
```

The suite passes on Python 3.12 locally, and HANDOFF reports 3.9 and 3.11 too (it uses only `zoneinfo`, no 3.11-only syntax). The Lambda runs 3.11.
Tests never touch AWS or the network: they inject fake `boto3` modules through
`sys.modules` and use in-memory fake tables. `lambda/testdata_calendar_2026_2027.txt`
is real registrar text, so the parser is tested against reality, not a guess.

What the tests cover well: the planner's holiday rule, every cron-hour/timestamp
pairing, message rendering, submission detection, the API's validation and routes,
roster parsing and the shrink guard. What they do not: real DynamoDB, real Slack,
real Google, the dashboard JavaScript, and the CDK wiring (`npm test` is a
placeholder that always passes).

### Check the CDK still builds

```bash
npm run build:lambda                  # assemble build/lambda/ with deps for Python 3.11
npx tsc --noEmit -p .                 # type-check the stack
npx cdk synth --quiet -o /tmp/synth   # catches wiring mistakes (env vars, routes, IAM)
```

Run `cdk` commands from the repo root; `cdk.json` is resolved from the current
directory. Inspect `/tmp/synth/*.template.json` to confirm a route, an environment
variable or an IAM statement exists.

### Test the Slack path for real

`scripts/smoke_slack.py` drives the **deployed** dispatcher through a full
post/remind/ping cycle using a scratch `Fa26 week 99` row and a test channel
override, so it never touches the real channel or the real plan.

```bash
python3 scripts/smoke_slack.py timed --channel C08AMHKSB1P --user <your Slack ID>
python3 scripts/smoke_slack.py cleanup --channel C08AMHKSB1P --user <your Slack ID>   # if it crashed
```

`C08AMHKSB1P` is `#bot-test`. Two harness traps (already handled, but they explain
odd results if you edit it): the ping's search window ends at the exact `now` it is
given, so replaying an old `ping_at` finds nothing and @s everyone; and giving all
three timestamps the same hour fires post, remind and ping together.

### Try a plan without writing it

```bash
# Compute any semester from the built-in dates, no AWS needed
cd lambda && python3 -c "
import planner
for w in planner.build_plan(planner.FALLBACK_CALENDARS['Fa26']):
    print(w['week'], w['mode'], w['post_at'], w['remind_at'], w['ping_at'])"
```

---

## 7. Configuration and deploy

### `.env` (repo root, gitignored, the only source of deployed config)

| Key | Used by | Notes |
|---|---|---|
| `SLACK_TOKEN` | dispatcher | Bot token. Plain Lambda environment variable (not in Secrets Manager). |
| `SLACK_CHANNEL`, `SLACK_CHANNEL_ID` | dispatcher | Use the **ID** (`C...`). History APIs need the ID, not the name. |
| `MEMBER_SHEET_ID` | refresher | The `/d/<ID>/` part of the sheet URL. |
| `GOOGLE_SA_SECRET` | refresher | **Name** of the Secrets Manager secret holding the service-account JSON. If unset, the refresher falls back to the sheet's public CSV export, which only works for a link-viewable sheet. |
| `MEMBER_SHEET_GRID` | refresher | Only used on that public-CSV fallback. |
| `EXCLUDE_SUBTEAMS` | refresher | Comma-separated status labels that get no thread. Default `On Leave`. |
| `SUBTEAMS` | refresher | Allowlist. **Leave empty.** |
| `EDIT_PASSPHRASE` | api | Gates every write. Empty = all writes refused. |
| `PAGES_ORIGIN` | api, API Gateway | CORS origin, e.g. `https://cornell-university-combat-robotics.github.io`. No path. |

`.env` may also contain `AWS_REGION`, `ACCOUNT_ID`, `AWS_ACCESS`,
`AWS_SECRET_ACCESS`, `MEMBER_SHEET_PUBLIC` and `MEMBER_SHEET_RANGE`. **Nothing in
this repo reads them** (`MEMBER_SHEET_RANGE` is copied into the refresher's
environment but never used). Deploys use your normal AWS CLI credentials and
profile; the stack has no hard-coded account or region and deploys to `us-east-1`
as configured there. Remove the dead keys, especially the credential-looking ones,
so nobody thinks they are the source of truth.

Because `.env` is the only source, **the deployed configuration is not
reproducible from the repo.** Keep a copy somewhere safe. Editing a Lambda's
environment in the AWS console works until the next `cdk deploy`, which silently
resets it to `.env`. Always change `.env` and redeploy.

### Deploy

```bash
npm run build:lambda          # fresh build/lambda/ (also runs automatically via `prebuild`)
npx cdk diff                  # read this first, every time
npx cdk deploy
```

* A deploy replaces all four functions' code at once.
* The table is `RETAIN`: deploys and even `cdk destroy` do not delete plan data.
* `cdk deploy` prints `ApiUrl`. If it ever differs from `API_BASE` in `docs/index.html`, update the HTML and push to `main`.
* **Deploy the backend before merging dashboard changes that call new routes**, or the page will call a route that does not exist yet.

### The Google service account

The sheet is private. Create the secret once, and share the sheet (Viewer) with the
service account's `client_email`:

```bash
aws secretsmanager create-secret --name weekly-report/google-service-account \
  --secret-string file://service_account.json
```

An unshared sheet returns **403**, not an empty roster. The refresher reads the
secret at runtime; the key is never bundled.

### First-time setup from nothing

1. Create the Slack app and bot token with the scopes in section 4.3; **invite the bot to the channel.**
2. Create the Google service account, store its JSON in Secrets Manager, share the sheet with it.
3. Fill `.env`. `npm install && npm run build:lambda && npx cdk bootstrap && npx cdk deploy`.
4. Seed the semester: invoke the planner with `{"term":"Fa","year":2026}` (add `"dry_run":true` first).
5. Invoke the refresher with a large `horizon_days` so the first weeks get rosters.
6. Set `API_BASE` in `docs/index.html` to the `ApiUrl` output; enable Pages on `main` `/docs`.
7. Run the smoke test against a test channel.

---

## 8. Operating it

### Find the resources

Physical names carry a hash that changes if a resource is recreated. Look them up
instead of copying them:

```bash
aws lambda list-functions --region us-east-1 \
  --query "Functions[?starts_with(FunctionName,'WeeklyReportLambdaCdkStack')].FunctionName" --output text
aws cloudformation describe-stacks --stack-name WeeklyReportLambdaCdkStack \
  --query "Stacks[0].Outputs" --region us-east-1        # ApiUrl, PlanTableName
```

### Logs

Each log line is prefixed `[planner]`, `[refresher]`, `[dispatcher]` or `[api]`.

```bash
aws logs tail /aws/lambda/<function-name> --since 2h --follow --region us-east-1
aws logs filter-log-events --log-group-name /aws/lambda/<function-name> \
  --filter-pattern '"REFUSING"' --region us-east-1
```

The dispatcher logs `nothing due` on every quiet run and `ran [...] of [...]` when it acts. **No alarm exists**, so there is no notification when a run
fails; you only find out by looking.

### Run a function by hand

```bash
aws lambda invoke --function-name <name> --region us-east-1 \
  --cli-binary-format raw-in-base64-out --payload '{"dry_run": true}' /dev/stdout
```

| Function | Useful payloads |
|---|---|
| planner | `{"term":"Fa","year":2027,"dry_run":true}` |
| refresher | `{"horizon_days":120,"dry_run":true}`, `{"force":true}`, `{"now":"2026-10-01T09:00:00"}` |
| dispatcher | `{"now":"2026-10-09T19:00:00","dry_run":true}`; add `"channel":"<test channel id>"` to post somewhere safe |

### Read or fix a row directly

```bash
T=<PlanTableName>
aws dynamodb get-item --table-name $T --region us-east-1 \
  --key '{"sem":{"S":"Fa26"},"week":{"N":"7"}}'

# Re-stamp a week as posted (see the posted_at trap)
aws dynamodb update-item --table-name $T --region us-east-1 \
  --key '{"sem":{"S":"Fa26"},"week":{"N":"7"}}' \
  --update-expression "SET posted_at = :p" \
  --expression-attribute-values '{":p":{"S":"2026-10-09T08:00:00-04:00"}}'
```

```bash
# Pause or resume without the dashboard
aws dynamodb put-item --table-name $T --region us-east-1 \
  --item '{"sem":{"S":"SETTINGS"},"week":{"N":"0"},"kind":{"S":"settings"},"paused":{"BOOL":true}}'
```

Prefer the dashboard for anything it can do, since it validates. Use raw
DynamoDB edits for fields the dashboard cannot touch (`posted_at`, `roster_*`).

---

## 9. When it breaks

Work from the symptom. Check the logs first (section 8): the answer is usually in
one line.

| Symptom | Most likely cause | Check | Fix |
|---|---|---|---|
| **No threads on Friday / deadline-day morning** | Roster missing on that week | `get-item` for the week: is `rosters` present? Dispatcher log: `has no rosters; refusing to post` | Fix the sheet; invoke refresher with a large `horizon_days` (or press the dashboard button) **before** the post hour. After the hour, post the threads by hand and stamp `posted_at`. |
| | Plan for the semester does not exist | `GET /plan?sem=...` returns zero weeks | Section 9.2 |
| | Bot is paused | Red bar on the dashboard; dispatcher log `PAUSED, skipping` | Press **Resume bot**. The dropped thread is not sent afterwards: post it by hand and stamp `posted_at` |
| | Schedules disabled, or function erroring | EventBridge Scheduler console; dispatcher log group for the hour | Re-enable / fix the error |
| | Bot not in the channel, or token revoked | Log shows `not_in_channel` / `invalid_auth` | Invite the bot / update `SLACK_TOKEN` in `.env`, redeploy |
| **Only some subteams got a thread** | Subteam renamed or mislabeled in the sheet | The week's `rosters` keys vs the sheet | Fix the sheet, refresh, post the missing thread by hand in the same format. The 11 PM check scans the channel, so a hand-posted thread still counts. |
| **Ping @-ed everyone** | Thread was posted by hand, or submissions were replies outside the thread / wrong file type | Did people reply *in the thread* with png, jpg, jpeg, pdf or heic? | Tell people; add a type to `ACCEPTED_FILETYPES` if legitimate |
| **No ping at all** | `posted_at` unset: the ping refuses by design | Log: `never posted; refusing to ping` | Stamp `posted_at` if the threads really are up |
| **Reminder fired twice / post fired twice** | `posted_at` was lost (re-seed trap) and the cron re-fired | Section 11 | Stamp `posted_at` |
| **A week's times are wrong** | Calendar parse drifted, or an edit | Meta box on the dashboard vs Cornell's calendar | Edit the week in the dashboard |
| **Event never fired but the plan looks right** | The hour is not one of the five | `remind_at`/`post_at`/`ping_at` hour | Move it to a legal hour (the API now blocks this; an old or hand-edited row can still have it) |
| **Dashboard: "Could not load the plan"** | API unreachable, or `API_BASE` stale | Browser dev tools, Network tab | Update `API_BASE`; check CORS (`PAGES_ORIGIN`) |
| **Dashboard save: 401** | Wrong passphrase | | Check `EDIT_PASSPHRASE` in the deployed function |
| **Dashboard save: 400 ... "could never fire"** | Hour not in the five | | Pick a legal hour |
| **Update members: 403 from Sheets** | Sheet not shared with the service account | `client_email` in the secret | Share the sheet (Viewer) |
| **Update members: "roster fell from X to Y"** | Shrink guard | Sheet labels | Fix the sheet, or re-run with `force` if real |
| **Refresher: "nothing upcoming"** | No thread inside the horizon | | Raise `horizon_days` |
| **Roster tagged "stale"** | No tab named exactly `Fall 2026` etc. | Tab names | Rename or add the tab |
| **Deploy: `--app is required`** | Not in the repo root | | `cd` to the repo root |
| **Deploy: `Cannot find asset build/lambda`** | `build/lambda` missing | | `npm run build:lambda` |
| **Lambda: `No module named 'slack_sdk'` / `pypdf`** | Deployed without dependencies | `ls build/lambda` | `npm run build:lambda`, redeploy. This exact failure happened for the first planner runs. |
| **Everything silent in a new semester** | The planner did not run or failed | Planner log group around Aug 1 / Jan 1 | Section 9.2 |

### 9.1 A thread went up for the wrong people, or twice

If the dispatcher raised partway through posting, **`posted_at` was never
stamped**, but some threads are already in Slack (the code posts them in a loop,
then stamps). Do not just re-invoke it, or the early threads post again. Look at the
channel, post the missing ones by hand in the exact format
(`WEEK 5 <subteam> thread for Weekly Report. DUE AT 11:59 PM ON SUNDAY. <@U..> ...`),
then stamp `posted_at` so the ping runs.

### 9.2 The planner did not produce a semester

1. Read the planner log around 09:00 on Aug 1 / Jan 1. You are looking for `calendar fetch/parse failed` or `No calendar for FaXX`.
2. If the registrar PDF is the problem (not yet updated for the new year, format changed, or a bot-block, see section 11), build the semester yourself:
   * Add a `FALLBACK_CALENDARS` entry in `lambda/planner.py` (section 10.1), run the tests, deploy, then invoke the planner with `{"term":..,"year":..}`, **or**
   * if you cannot deploy, ask someone to run the planner locally with the dates and write the rows to the table.
3. Confirm on the dashboard that 16 weeks exist, then run **Update members**.

---

## 10. Changing it: recipes

Each recipe lists every place you must touch. "Test" means `python3 -m pytest lambda -q`.

### 10.1 Add a semester's calendar by hand (when the PDF fails)

Edit `FALLBACK_CALENDARS` in `lambda/planner.py`. Copy an existing entry.

* `instruction_begins`: the "Instruction Begins" date.
* `no_class`: inclusive ranges. For a break, **start = "Break Begins", end = the day before "Instruction Resumes"**. The PDF lists breaks as pairs of rows, not ranges. Single holidays are `(day, day)`.
* `last_instruction_day`: "Last Day of Instruction".
* Do **not** list the study/exam period: week 16 must stay a reporting week.

Then test, deploy, and run the planner (`dry_run` first). Check that the printed weeks match the calendar: a break that starts Saturday must give a `FRIDAY` week, a Wednesday-start break a `TUESDAY` week, and a full-week break `SKIP`.

### 10.2 Change when reminders, pings or posts happen (for everyone)

1. Edit `build_week` in `planner.py`.
2. Make the **same change** in `apply_mode_defaults` in `api.py`. They must agree (a test checks).
3. Every hour you use must be in `dispatcher.CRON_HOURS`. If it is not, do 10.3.
4. Update `docs/README.md` and the table in `README.md`.
5. Test. Deploy. **Existing plan rows keep their old times**: re-run the planner for the semester (this skips `overridden` weeks) or edit weeks in the dashboard. Read the `posted_at` trap in section 11 first if any week has already posted.

### 10.3 Add or remove a dispatcher hour (a new time of day)

Four places, none checked against each other:

1. `CRON_HOURS` in `lambda/dispatcher.py`
2. `dispatcherHours` in `lib/weekly_report_lambda_cdk-stack.ts` (the schedule id is derived from the hour)
3. The `<option>` list under `fPostHour` **and** the array in `hourOptions()` in `docs/index.html`
4. The hour lists in `README.md` and `docs/README.md`

Then `cdk diff` should show exactly one new (or removed) schedule. Tests follow `CRON_HOURS` automatically.

### 10.4 Change what the Slack messages say

`render_thread_messages`, `render_reminder` and the strings in `ping_non_submitters`, all in `dispatcher.py`. Tests assert the exact text, so update them in the same change. Keep the thread starter's `WEEK N <subteam> thread...` prefix if anyone relies on it. Note the deadline text always says `11:59 PM` and the weekday of `due`; the time of day of `due` is not used.

### 10.5 Change what counts as a submission

`ACCEPTED_FILETYPES` in `dispatcher.py` (Slack's `filetype` value, e.g. `heic`, not the MIME type), and `_collect_repliers_with_files` for the logic. There is a parametrised test over every accepted type.

### 10.6 Add, rename or remove a subteam, or exclude a status label

* Add / rename / remove a subteam: **edit the sheet only.** No code, no deploy.
* New status label that should get no thread (like `On Leave`): add it to `EXCLUDE_SUBTEAMS` in `.env` (comma-separated), `cdk deploy`.
* Change which sheet tab or columns: tab name by renaming the tab (the code looks for `Fall 2026` / `Spring 2027`); column names by adding spellings to `_SLACK_ID_HEADERS` / `_SUBTEAM_HEADERS` in `refresher.py`.
* `MEMBER_SHEET_TAB` is read by the refresher but the stack never passes it. To use it, add it to the refresher's `environment` in the stack.

### 10.7 Point the bot at a different Slack channel

1. Invite the bot to the channel.
2. Change `SLACK_CHANNEL_ID` (and `SLACK_CHANNEL`) in `.env`; `cdk deploy`.
3. Try it first with the dispatcher's `channel` override and the smoke test against a test channel.
4. Update the channel in the docs.

### 10.8 Rotate secrets

| Secret | How |
|---|---|
| Slack token | Update `SLACK_TOKEN` in `.env`, `cdk deploy`. |
| Edit passphrase | Update `EDIT_PASSPHRASE` in `.env`, `cdk deploy`, tell the leads. (An earlier value is in the public git history. Treat it as known.) |
| Google key | Create a new key for the service account, `aws secretsmanager put-secret-value` on the same secret. No redeploy. |

### 10.9 Change the number of weeks, the weeks' alignment, or the deadline day

Not a one-liner. `WEEKS_PER_SEMESTER` in `planner.py` controls the count, but the
planner assumes Monday-to-Sunday tiles and a **Sunday** deadline (`classify_week`,
`build_week`, and the `week_start + 6` in `api.apply_mode_defaults`). A different
deadline weekday means changing all three plus the mode names. Also search tests
and docs for "16" and "Sunday". Do this one with the tests open.

### 10.10 Add a field to a week and edit it from the dashboard

1. Add the name to `EDITABLE_FIELDS` and validate it in `validate_fields` (`api.py`).
2. Add a control to the editor `<dialog>` in `docs/index.html` and include it in the `fields` the `close` handler sends. Send only what changed.
3. Make the planner write it (`build_week`) if it is a default, and the dispatcher read it if it matters.
4. Tests for the validation. Deploy the API **before** merging the page.

### 10.11 Add a new API route

Add the handler and route branch in `api.py`; add `httpApi.addRoutes(...)` in the stack (a route that is not registered in API Gateway returns 404 before reaching the code); grant the Lambda any new IAM it needs; add a test. Gate it with `check_passphrase` if it writes.

### 10.12 Add alerting (the biggest missing safety net)

Nothing notifies anyone when a function fails. A minimum viable version, in the stack:

```ts
import * as cloudwatch from 'aws-cdk-lib/aws-cloudwatch';
import * as sns from 'aws-cdk-lib/aws-sns';
import * as subs from 'aws-cdk-lib/aws-sns-subscriptions';
import * as actions from 'aws-cdk-lib/aws-cloudwatch-actions';

const alerts = new sns.Topic(this, 'Alerts');
alerts.addSubscription(new subs.EmailSubscription(process.env.ALERT_EMAIL ?? ''));
[plannerFn, refresherFn, dispatcherFn, apiFn].forEach((fn, i) => {
  new cloudwatch.Alarm(this, `Errors${i}`, {
    metric: fn.metricErrors({ period: cdk.Duration.hours(1) }),
    threshold: 1, evaluationPeriods: 1,
    treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
  }).addAlarmAction(new actions.SnsAction(alerts));
});
```

Set `ALERT_EMAIL` in `.env` (an empty address fails at deploy) and confirm the
subscription email SNS sends. This snippet was synthesized and produces 4 alarms,
1 topic and 1 subscription. It catches the planner's `RuntimeError` on a missing calendar, an empty-roster
raise before a post, and a failed refresher run. It does **not** catch a quiet
`nothing due` that should have been something; that needs a reconciling check
(section 11).

### 10.13 Upgrade the Python runtime or CDK

Lambda runtimes are deprecated on a published AWS schedule; check it each year.
Change `Runtime.PYTHON_3_11` in the stack **and** `RUNTIME_VERSION` in
`scripts/build-lambda.sh` together, rebuild, run the tests on that version, deploy,
and run the smoke test. CDK is pinned (`aws-cdk` 2.143.0, `aws-cdk-lib` 2.143.0);
upgrade both together and read `cdk diff` carefully.

---

## 11. Known gaps and traps

Ordered by how likely they are to hurt.

1. **Fall 2027 may not generate.** `FALLBACK_CALENDARS` stops at `Sp27`, and the registrar PDF checked in October 2026 held only 2026-2027. If the PDF does not contain Fall 2027 when the Aug 1, 2027 run fires, `fetch_calendar` raises `No calendar for Fa27`, no plan is written, the dispatcher stays silent all semester, and nothing alerts. Fix before then: add `Fa27` / `Sp28` entries once Cornell publishes (recipe 10.1) and add alerting (10.12). Never guess dates.
2. **A planner re-run or `/plan/reset` drops `posted_at`.** `write_plan` carries over `rosters` and `roster_updated_at` but not `posted_at`, `roster_tab` or `roster_is_fallback`. Re-seeding after a week has posted clears `posted_at`: the ping then refuses ("never posted"), and the post hour can fire again. Verified by simulation. Until it is fixed in `write_plan`, do not re-seed or reset a semester after week 1 has posted without re-stamping `posted_at` for every posted week afterward (section 8).
3. **No alerting at all.** No alarm, no DLQ, no notification. Every failure above is silent unless someone reads CloudWatch. See 10.12.
4. **PDF fetch can be blocked.** The planner's `urllib` call uses Python's default User-Agent. From a laptop in October 2026 the registrar answered `202` with an empty body (a bot challenge), which `pypdf` then fails on, triggering the fallback. A browser-style `User-Agent` header returned the real PDF. The deployed planner did parse the PDF in July 2026, so this is intermittent or network-specific, not constant. Adding a browser User-Agent in `fetch_calendar` is a one-line hardening.
5. **No catch-up.** This also applies to the pause switch: events due while paused are never sent. Matching is `(date, hour)`. If a scheduled run is skipped or delayed past its hour, that event never happens. The "reconciling dispatcher" (ask "what is due and not done?") is not built; `posted_at` is the groundwork for it.
6. **Partial posting is not atomic.** Threads are posted in a loop and `posted_at` is stamped only after all of them (section 9.1).
7. **`SUBTEAMS` allowlist is a trap.** If set, a renamed subteam drops its members while the run reports success. Keep it empty and use `EXCLUDE_SUBTEAMS`. The shrink guard now catches a drop of more than 25%.
8. **Unauthenticated `GET /plan` returns every member's Slack ID**, and the dashboard publishes the API URL. The edit passphrase from an earlier version is in the public git history, and a Slack token was committed historically (not rotated at the owner's choice, per HANDOFF). Accepted deliberately; treat all of it as public. The proper fix is auth on the API and rotating both secrets.
9. **`SLACK_TOKEN` is a plain Lambda environment variable**, while the Google key is in Secrets Manager. No good reason for the difference.
10. **The five hours are duplicated** across Python, the stack and the HTML with no test tying them together (section 5). A cheap fix is a test that parses `dispatcherHours` out of the `.ts` file and compares it to `CRON_HOURS`.
11. **`npm test` passes vacuously.** The Jest file is a placeholder. Real assertions (`Template.fromStack`) would catch missing routes and IAM.
12. **No CI.** Nothing runs the tests, `build:lambda` or `cdk synth` on a pull request.
13. **The dashboard cannot create a semester, reset edits, or correct calendar dates.** Only per-week edits and the bot-wide pause switch. REDESIGN.md describes more than exists.
14. **`API_BASE` is hard-coded** in `docs/index.html`.
15. **Week 16 is always a reporting week** even though it lands in finals; that was chosen for tidiness, not derived from the calendar.
16. **`MEMBER_SHEET_TAB` is read but never set**, so it does nothing.
17. **Leftover files** (section 2).
18. **Local Node 18 is end-of-life.** The CDK CLI prints a banner saying so (and `pnpm` refuses to run on it). Everything still works; upgrade Node before the CDK or its dependencies drop it.

---

## 12. Maintenance calendar

| When | Do |
|---|---|
| **Late July** | Make sure the fall `FALLBACK_CALENDARS` entry exists, or that Cornell's PDF lists the fall. Confirm the Slack token, sheet access and secrets still work (run the refresher `dry_run`). |
| **Aug 1, after 09:00 ET** | Open the dashboard, select the new semester, confirm 16 weeks and the right dates. Read the planner log. |
| **Before the first Friday of classes** | Add the semester's sheet tab (`Fall 2027`), run **Update members**, check the subteam counts, and watch the first thread post. |
| **Each Thursday, first weeks of term** | Check the Thursday refresher log; confirm no `REFUSING`. |
| **Dec / May** | Week 16 is due during finals. Decide whether to skip it (dashboard Edit -> Skip). |
| **Jan 1, after 09:00 ET** | Same as Aug 1 for spring. |
| **Once a year** | Check the Lambda Python runtime deprecation schedule. Rotate the Slack token and Google key if they expire. Run `npm audit` and consider a CDK upgrade. |
| **When officers change** | Hand over the `.env` copy, AWS access, Slack app ownership, Google service-account access, and the dashboard passphrase. Update the tech contact in `docs/README.md`. |
