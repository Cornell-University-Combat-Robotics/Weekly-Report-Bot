# Handoff — date-driven rebuild

State of the weekly-report bot after the rebuild described in
[REDESIGN.md](REDESIGN.md). Read this first if you are picking the project up;
[README.md](README.md) covers day-to-day operation.

**Status: deployed, seeded for Fa26, and proven end to end.** The Slack path was
smoke-tested against the deployed dispatcher on 2026-08-15. Week 1's roster is
loaded and was corrected on 2026-08-27 after the subteams were renamed (see §5). First unattended activity is **Fri Aug 28 2026, 19:00 ET**.

Two things to know before touching the harness (`scripts/smoke_slack.py`), both
learned the hard way:

- `submission_window` runs to the **exact** `now` it is handed, while matching
  only uses `(date, hour)`. Replaying a seeded `ping_at` therefore searches a
  window that closed before the test posted its own thread — it finds nothing
  and @s everyone, which looks exactly like a broken submission check.
- All three of a week's timestamps sharing an hour makes `find_actions` fire all
  of them at once, so asking for a ping also emits a reminder.

The harness arms exactly one timestamp per invocation and passes real wall-clock
time. Production is unaffected by both: there `now` is the real cron time.

---

## 1. What changed

The recurring-cron + governor model was replaced with a 16-week plan stored in
DynamoDB as the single source of truth. Holidays, moved deadlines, skipped weeks
and human edits are all just rows, which collapses ~24 per-team schedules into 8
fixed ones and makes out-of-semester silence structural.

| Lambda | Trigger | Role |
|---|---|---|
| `planner` | Aug 1 / Jan 1 | parse registrar PDF → write 16 weeks |
| `refresher` | Thursdays 03:00 | sheet → per-subteam Slack IDs on upcoming weeks |
| `dispatcher` | 08/18/19/21/23 daily | act on what the plan says is due now |
| `api` | HTTP API | back the Pages dashboard |

Deleted: `governor.py`, `creator.py`, `load_member_info.py`, `member_slackid.py`,
six root-level one-off scripts, and the old `lambda_function.py`. Untracked
originals were backed up to a scratchpad that **no longer exists** — anything
still needed must come from git history.

Live surfaces:
- Dashboard — https://cornell-university-combat-robotics.github.io/Weekly-Report-Bot/
- API — `https://th8ci5pa87.execute-api.us-east-1.amazonaws.com`
- Secret — `weekly-report/google-service-account`

---

## 2. Verified against production

- Fa26 seeded: 16 weeks, wk7 `FRIDAY` Oct 9, wk14 `TUESDAY` Nov 24
- Live PDF parse agrees **exactly** with the hardcoded fallback
- Refresher reads the private sheet via Sheets API; 7 subteams as of Fa26
- Edit endpoint round-trips; `/plan/reset` clears overrides
- 181 unit tests pass on Python 3.9 and 3.11 with network hard-blocked
- 8 CDK schedules live; 21 legacy schedules confirmed `DISABLED`; two `ENABLED`
  classic rules are one-shot crons for Feb 2025 and can never fire again

**The Slack posting path was unverified at the time of writing** — every
`dry_run` returns before the Slack client is constructed. It was proven end to
end on 2026-08-15; see §5.

---

## 3. Latent breakages found while verifying

Each of these was already broken before the rebuild and would have surfaced as
silence in the middle of the semester:

1. **No dependencies were deployed at all.** `pip install -r requirements.txt -t .`
   had never been run, so every Slack post would have failed on
   `ModuleNotFoundError: slack_sdk`.
2. **The calendar PDF lists breaks as row pairs** — `Break Begins` /
   `Instruction Resumes` — not as ranges. Reading one row marked a single day off
   and misclassified the weeks either side *while still passing a plausibility
   check*. Would have set wk7's deadline during fall break and wk14's on
   Thanksgiving Sunday.
3. **The member workbook has one tab per semester**, but `MEMBER_SHEET_GRID` and
   the old `worksheets()[-1]` both resolved to the **2020-2021** tab.
   `MEMBER_SHEET_RANGE` named `Sheet1`, which does not exist.
4. **`service_account.json` had a stray trailing byte** making it invalid JSON —
   so the old roster sync could not have been working either.
5. **`On Leave` was being treated as a subteam**, so those members would have been
   sent a thread and pinged at 23:00 for not filing reports.
6. **The refresher's 5-day horizon was computed from the run time**, so a 03:00
   Thursday run missed a Tuesday 08:00 thread by five hours — exactly the
   Thanksgiving case it existed to cover. Caught by a test.
7. **The dashboard's edit modal** compared `datetime-local` values (which drop
   zero seconds) against stored values that keep them, so every save looked like
   a time edit and suppressed the server-side mode defaults.

---

## 4. Decisions made, and why

| Decision | Rationale |
|---|---|
| Sheets API + Secrets Manager, not public CSV | The sheet is private (401). Key is fetched at runtime, never bundled. |
| `SUBTEAMS` allowlist pinned to 6 names | `On Leave` would otherwise get a thread. Reverses REDESIGN §7's sheet-derived preference; status labels change more often than subteams. |
| Missing semester tab → newest tab + `roster_is_fallback` | Bot keeps working; staleness shows in the dashboard rather than only CloudWatch. Chosen over failing loudly, since empty rosters mean no thread at all. |
| Deps built into `build/lambda/` | Vendoring beside source shadowed the local interpreter and broke tests on 3.9. |
| `EDIT_PASSPHRASE` kept in `.env` only | The original guessable value was public in the old repo's history and has since been changed. See open risk below. |
| Branch + PR rather than commit to `main` | 4,200-line change on a public repo's default branch. |

---

## 5. Open items

### Before the semester starts (Aug 28)

- [x] **Refresher run for real (2026-08-15).** `{"horizon_days": 14}` — the
      default 5-day horizon reaches nothing this far out. Wrote Fa26 week 1:
      **49 members across 6 subteams**, `roster_tab = "Spring 2026"`,
      `roster_is_fallback = true`. All four attribute names are legal; the one
      never-executed write path is now retired.
- [x] **Decided: roster = newest tab, no `Fall 2026` tab will be added.**
      `choose_tab` already prefers an exact semester name and otherwise takes the
      leftmost tab, so this needs no code. Consequence, accepted: week 1 mentions
      the Spring 2026 roster — graduates included, new members absent.
- [x] **Slack path proven end to end (2026-08-15, ~22:50 ET).** Deployed
      dispatcher, real token, live channel, via `scripts/smoke_slack.py` and a
      scratch `Fa26 / week 99` item. Verified: thread starter renders with a
      working mention and the right deadline day, reminder fires, ping names a
      non-submitter, a PDF reply in-thread flips it to the all-clear,
      `posted_at` gates the ping, and the scratch week cleans itself up.
      **This retires the "no Slack message has ever been sent" caveat.**
- [ ] **Error alarm → Slack.** No alarms, no DLQ. Today the only way to learn the
      Thursday refresher failed is to go looking.

### Roster: subteams renamed for Fa26 (2026-08-27)

The club reorganised. The Fa26 roster was written **into the existing
`Spring 2026` tab** (no `Fall 2026` tab was created), and the subteam names
changed with it:

    was:  TL, Marketing, Autonomous, Kinetic, Sportsman, Infinity
    now:  TL, Marketing, Autonomous, Circle, Rectangle, Triangle, Meche

The `SUBTEAMS` allowlist still named the old six, so the Thursday refresher
kept only 19 of 40 people — Circle, Rectangle, Triangle and Meche were filtered
out silently. Week 1 would have posted 3 threads instead of 7 and never asked
21 members for a report, while reporting success.

Caught 19 hours before the first post. Fixed by updating `SUBTEAMS` in `.env`
**and** on the deployed refresher, then re-running it: week 1 now carries 40
members across 7 subteams. This is exactly the trade-off recorded in §4 —
"status labels change more often than subteams" turned out to be wrong first.

Two things left behind by this fix:

- `roster_tab` still reads `Spring 2026` and `roster_is_fallback` is still
  `true`, because the tab holding the Fa26 roster is named for the wrong
  semester. Renaming it to `Fall 2026` would make `choose_tab` match exactly
  and clear the flag. Cosmetic, but the dashboard's staleness signal is
  meaningless until it is done.
- `SUBTEAMS` was changed directly on the Lambda as well as in `.env`, so the
  values agree but CDK has not been redeployed. The next `cdk deploy` writes
  the same value and is a no-op for this variable.

**Deferred (chosen deliberately under time pressure):** harden the filter so a
rename cannot silently drop people again — either invert it to "every subteam
except an excluded list" (`On Leave` is the only exclusion today), or have the
refresher refuse and alert when a refresh shrinks the roster sharply against the
previous run. Either would have caught this on its own.

### Slack token scopes (measured 2026-08-15)

Granted: `chat:write`, `chat:write.public`, `channels:history`,
`groups:history`, `reactions:read`, `incoming-webhook`.
**Missing: `channels:read`, `groups:read`.**

Submission detection is unaffected — `conversations.history` / `.replies` need
only `channels:history`. But `conversations.members` needs `channels:read`, so
the old empty-roster fallback could only ever have raised `missing_scope`. That
fallback has been removed rather than fixed.

### Reliability (before January's unattended run)

- [x] **The ping cascade is closed (2026-08-15).** The dispatcher now stamps
      `posted_at` after a successful post, refuses to ping a week that has none,
      and no longer falls back to the whole channel on an empty roster. A missed
      Friday post can no longer turn into Sunday `@`-mentions for a thread that
      was never posted. `posted_at` also makes a re-fired cron a no-op.
      Dispatcher's table grant went read-only → read-write for this.
- [x] **Empty rosters now raise** instead of returning `200 "ran"` while posting
      nothing. Visible in CloudWatch, and EventBridge can retry it.
- [ ] **Reconciling dispatcher.** `find_actions` still matches on `(date, hour)`,
      so an EventBridge retry landing at 20:05 for a 19:00 event matches nothing.
      `posted_at` is the first field this needs; the remaining work is asking
      "what is due and not done?" and moving to hourly crons.
- [ ] **GUI can strand an event.** `api.py` validates ISO format but not that a
      time lands on a cron hour; `14:00` produces a valid item that can never fire.

### Testing and CI

- [ ] **The cron-hours seam is duplicated, not shared.**
      `lib/…-stack.ts:211` and `lambda/test_dispatcher.py:34` both hard-code
      `[8, 18, 19, 21, 23]`. The test guaranteeing "every planned timestamp is
      caught by exactly one cron" asserts against a hand-copied constant, so
      changing the stack leaves the tests passing while the system breaks.
- [ ] **`npm test` passes vacuously** — `test/weekly_report_lambda_cdk.test.ts` is
      entirely commented out. Replace with `Template.fromStack` assertions.
- [ ] Real-DynamoDB tests (moto/LocalStack); Slack contract test; whole-semester
      simulation using the dispatcher's existing `now` override.
- [ ] No CI. PRs should run pytest (3.11), `build:lambda`, and `cdk synth`.

### Known risks accepted

- [ ] `GET /plan` is unauthenticated and returns Slack IDs. Anyone who finds the
      API URL — which the dashboard publishes — can read the roster. Edits need
      the passphrase. Deliberate; recorded so it stays a decision rather than a
      surprise.
- [ ] This repo started from a clean snapshot (Dec 2026). The previous repo,
      `weekly_report_lambda_cdk` (archived), still has an older Slack token and
      the original passphrase in its public history. Neither is the live value.
- [ ] `SLACK_TOKEN` is a plain Lambda env var while the Google key is in Secrets
      Manager. No reason for the inconsistency.

### Design questions left open

- [ ] **Should week 16 default to a report at all?** Fall 2026 instruction ends
      Dec 7; week 16 is study period + exams, due Sun Dec 13 mid-exams. "Always
      16" is chosen for tidiness, not derived from the calendar.
- [ ] Worth weighing: **drop DynamoDB and commit the plan as a file.** Removes the
      table, API, API Gateway and the passphrase problem, and makes every schedule
      change reviewable in a PR. Cost: edits need a deploy.
      (GitHub Actions as an AWS replacement was ruled out — scheduled workflows
      are disabled after 60 days of repo inactivity, i.e. every summer.)

---

## 6. Where things live

```
lambda/           pure source — 4 handlers + tests + PDF fixture (136 KB)
build/lambda/     deployment package, generated (gitignored)
scripts/          build-lambda.sh
docs/index.html   dashboard, self-contained
lib/              CDK stack
```

Build and deploy: `npm run build:lambda && npm run build && npx cdk deploy`.
Tests: `cd lambda && python3.11 -m pytest -q` (3.9 also works now).

A fuller design review — component map, semester walkthrough, trade-offs,
alternatives and a seven-layer test framework — was written to
`~/.claude/plans/continue-stateless-sunbeam.md`. Move it into the repo if it
should outlive the machine it was written on.
