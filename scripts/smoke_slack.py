#!/usr/bin/env python3
"""Drive the deployed dispatcher through a real post/remind/ping cycle.

This is the only test that exercises the Slack path end to end: the deployed
package's bundled slack_sdk, the token in the Lambda's environment, channel
membership, message rendering with real mentions, and both ping branches. Unit
tests stop at the fake client, and every `dry_run` returns before the Slack
client is even constructed.

It works by seeding one scratch week and pointing the dispatcher at it:

  sem  = Fa26   -- the dispatcher derives the semester from `now`, so a scratch
                   *semester* would put the submission window in a year with no
                   Slack history and make the "everyone submitted" branch
                   untestable. The week number is what keeps it isolated.
  week = 99     -- outside the real 1..16 range, so it cannot collide with a
                   planned week, and it renders as "WEEK 99", which reads
                   unmistakably as a test in a live channel.

Each step stamps its own event to the current hour just before firing it, rather
than replaying timestamps fixed at seed time. The dispatcher matches on
(date, hour), but `submission_window` runs to the exact `now` it is handed --
so replaying a seeded `ping_at` searches a window that closed before the test
posted its own thread, finds nothing, and @s everyone. That reads exactly like a
broken submission check and is purely an artefact of the harness.

    python3 scripts/smoke_slack.py seed
    python3 scripts/smoke_slack.py post
    python3 scripts/smoke_slack.py remind
    python3 scripts/smoke_slack.py ping       # pass 1: expect to be @-ed
    #   ... reply in-thread with a screenshot ...
    python3 scripts/smoke_slack.py ping       # pass 2: expect the all-clear
    python3 scripts/smoke_slack.py cleanup    # ALWAYS run this

`run` does the whole sequence, pausing for the reply. Cleanup happens in a
finally block, so an exception mid-run still removes the scratch week.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "build", "lambda"))

import boto3  # noqa: E402

ET = ZoneInfo("America/New_York")

SEM = "Fa26"
SCRATCH_WEEK = 99

DEFAULT_TABLE = (
    "WeeklyReportLambdaCdkStack-WeeklyReportPlanTableDB0758FC-AXIUBDUPWAH1"
)
DEFAULT_FUNCTION = (
    "WeeklyReportLambdaCdkStac-DispatcherLambda97FE7554-GOPwzFeJP48v"
)

BANNER_START = (
    ":test_tube: weekly-report bot smoke test starting — WEEK 99 is not real, "
    "please ignore the next few messages"
)
BANNER_END = ":test_tube: weekly-report bot smoke test complete — thanks!"


def _env_file_token() -> str:
    """SLACK_TOKEN from the repo's .env.

    The banners are the only thing this script posts itself (everything else
    goes through the deployed Lambda, which has its own token), so requiring the
    token to be exported into the shell just to send two messages is a trap --
    it fails as `not_authed` well after the run has started.

    Parsed rather than sourced: the file is UTF-8 with a BOM and its values are
    quoted with stray leading whitespace, both of which defeat a naive split.
    """
    path = os.path.join(os.path.dirname(__file__), "..", ".env")
    try:
        with open(path, encoding="utf-8-sig") as handle:
            for line in handle:
                line = line.strip()
                if line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                if key.strip() == "SLACK_TOKEN":
                    return value.strip().strip("'").strip('"')
    except OSError:
        pass
    return ""


def _table(name):
    return boto3.resource("dynamodb").Table(name)


def _get(args) -> dict:
    item = _table(args.table).get_item(
        Key={"sem": SEM, "week": SCRATCH_WEEK}
    ).get("Item")
    if not item:
        sys.exit("no scratch week found — run `seed` first")
    return item


def _arm(args, action: str) -> str:
    """Stamp the one event under test to the current hour; park the others.

    Two constraints pull against each other. The dispatcher matches on
    (date, hour), but `submission_window` runs to the *exact* `now` it is handed
    -- so replaying timestamps fixed at seed time makes the ping search a window
    that closed before the test posted its own thread. Stamping as we fire fixes
    that, but then all three events share an hour and `find_actions` fires all
    of them at once, so asking for a ping also emits a reminder.

    Hence: exactly one live timestamp per invocation. `post_at` is never cleared,
    only backdated, because the ping needs it as the window's start.
    """
    stamp = _naive(_this_hour())
    back = _naive(_this_hour() - dt.timedelta(hours=int(args.hours_back)))

    _table(args.table).update_item(
        Key={"sem": SEM, "week": SCRATCH_WEEK},
        UpdateExpression="SET post_at = :p, remind_at = :r, ping_at = :g",
        ExpressionAttributeValues={
            ":p": stamp if action == "post_at" else back,
            ":r": [stamp] if action == "remind_at" else [],
            ":g": stamp if action == "ping_at" else None,
        },
    )
    return stamp


def _this_hour() -> dt.datetime:
    return dt.datetime.now(ET).replace(minute=0, second=0, microsecond=0)


def _naive(moment: dt.datetime) -> str:
    return moment.replace(tzinfo=None).isoformat()


def _invoke(args, when: str) -> str:
    """Invoke the deployed dispatcher for one moment in the scratch week."""
    payload = {"now": when, "channel": args.channel}
    response = boto3.client("lambda").invoke(
        FunctionName=args.function,
        Payload=json.dumps(payload).encode(),
    )
    body = response["Payload"].read().decode()
    if response.get("FunctionError"):
        sys.exit(f"dispatcher failed: {body}")
    return body


def _say(args, text: str) -> None:
    """Post directly, outside the dispatcher — used only for the banners."""
    from slack_sdk import WebClient

    WebClient(token=args.token).chat_postMessage(channel=args.channel, text=text)


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------

def _scratch_item(args, post_at: dt.datetime) -> dict:
    now = _this_hour()
    return {
        "sem": SEM,
        "week": SCRATCH_WEEK,
        "week_start": post_at.date().isoformat(),
        "mode": "SMOKE_TEST",
        "skip": False,
        "overridden": True,
        # Without this the Thursday refresher would replace the roster of one
        # with all 49 members, and the next post would mention the whole club.
        "rosters_overridden": True,
        "rosters": {"TL": [args.user]},
        "post_at": _naive(post_at),
        "remind_at": [_naive(now)],
        "ping_at": _naive(now),
        "due": _naive(now.replace(hour=23, minute=59)),
    }


def seed(args) -> None:
    """Write the scratch week. Each step re-stamps its own event as it fires."""
    item = _scratch_item(args, _this_hour())
    _table(args.table).put_item(Item=item)
    print(f"seeded {SEM} week {SCRATCH_WEEK}: post {item['post_at']}, "
          f"remind {item['remind_at'][0]}, ping {item['ping_at']}")
    print(f"roster of one: {args.user}  ->  channel {args.channel}")


def replay_ping(args) -> None:
    """Re-test only the ping against a thread and reply already in the channel.

    Posts exactly one message instead of re-running the whole cycle, which
    matters when the target is a live channel. Backdates post_at so the
    submission window reaches back over the existing thread.
    """
    item = _scratch_item(args, _this_hour() - dt.timedelta(hours=int(args.hours_back)))
    item["posted_at"] = item["post_at"]  # satisfy the no-ping-without-a-post guard
    _table(args.table).put_item(Item=item)
    try:
        _arm(args, "ping_at")  # ping only — no reminder tagging along
        print(f"window starts {_get(args)['post_at']} — reaching back over the "
              "existing thread")
        print("ping   ->", _invoke(args, _naive(dt.datetime.now(ET))))
    finally:
        cleanup(args)


# Real wall-clock `now` throughout: the hour is what the dispatcher matches on,
# but the minutes are what decide whether a reply posted moments ago falls
# inside the submission window.

def post(args) -> None:
    _get(args)
    _arm(args, "post_at")
    print("post   ->", _invoke(args, _naive(dt.datetime.now(ET))))


def remind(args) -> None:
    _get(args)
    _arm(args, "remind_at")
    print("remind ->", _invoke(args, _naive(dt.datetime.now(ET))))


def ping(args) -> None:
    item = _get(args)
    if not item.get("posted_at"):
        sys.exit("scratch week has no posted_at — run `post` first (this is "
                 "the guard working as intended)")
    _arm(args, "ping_at")
    print("ping   ->", _invoke(args, _naive(dt.datetime.now(ET))))


def cleanup(args) -> None:
    _table(args.table).delete_item(Key={"sem": SEM, "week": SCRATCH_WEEK})
    print(f"deleted {SEM} week {SCRATCH_WEEK}")


def run(args) -> None:
    # Outside the try on purpose: if the channel cannot even be posted to, there
    # is nothing seeded yet and so nothing to clean up. Cleaning up in that case
    # only prints a misleading "deleted" line for a key that never existed.
    _say(args, BANNER_START)
    try:
        seed(args)
        post(args)
        remind(args)
        print("\n--- ping pass 1: you should be @-ed as a non-submitter ---")
        ping(args)
        input("\nNow reply IN-THREAD to the WEEK 99 message with a screenshot, "
              "then press Enter... ")
        print("\n--- ping pass 2: expect the all-clear ---")
        ping(args)
    finally:
        cleanup(args)
        try:
            _say(args, BANNER_END)
        except Exception as exc:  # never mask the real failure
            print(f"(could not post the closing banner: {exc})")


def timed(args) -> None:
    """Full cycle on a real clock: post now, remind at +N, ping at +M minutes.

    The dispatcher matches on (date, hour), so these offsets cannot come from
    the stored timestamps -- everything inside one hour would fire at once.
    Each step is armed and invoked at the real moment instead, which is also
    what keeps the ping's submission window over the actual reply.
    """
    import time

    start = dt.datetime.now(ET)

    def wait_until(minutes: int) -> None:
        delay = (start + dt.timedelta(minutes=minutes) - dt.datetime.now(ET)).total_seconds()
        if delay > 0:
            print(f"    ... waiting {delay:.0f}s for T+{minutes}m", flush=True)
            time.sleep(delay)

    _say(args, BANNER_START)
    seed(args)
    try:
        print("T+0m  post", flush=True)
        post(args)
        for minutes in [int(m) for m in str(args.remind_mins).split(",") if m.strip()]:
            wait_until(minutes)
            print(f"T+{minutes}m  remind", flush=True)
            remind(args)
        wait_until(int(args.ping_mins))
        print(f"T+{args.ping_mins}m  ping", flush=True)
        ping(args)
    finally:
        cleanup(args)
        try:
            _say(args, BANNER_END)
        except Exception as exc:
            print(f"(could not post the closing banner: {exc})")


STEPS = {
    "seed": seed, "post": post, "remind": remind,
    "ping": ping, "cleanup": cleanup, "run": run,
    "replay-ping": replay_ping, "timed": timed,
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=sorted(STEPS))
    parser.add_argument("--channel", default=os.environ.get("SMOKE_CHANNEL"),
                        help="channel ID to post into")
    parser.add_argument("--user", default=os.environ.get("SMOKE_USER"),
                        help="the one Slack user ID in the scratch roster")
    parser.add_argument("--remind-mins", default="2,5",
                        help="timed only: minutes after the post to remind")
    parser.add_argument("--ping-mins", default=10,
                        help="timed only: minutes after the post to ping")
    parser.add_argument("--hours-back", default=3,
                        help="replay-ping only: how far back the submission "
                             "window should reach")
    parser.add_argument("--table", default=DEFAULT_TABLE)
    parser.add_argument("--function", default=DEFAULT_FUNCTION)
    parser.add_argument("--token",
                        default=os.environ.get("SLACK_TOKEN") or _env_file_token(),
                        help="only needed for the banner messages in `run`; "
                             "read from .env if not given")
    args = parser.parse_args()

    if args.step in ("seed", "run", "replay-ping", "timed") and not args.user:
        parser.error("--user is required (or set SMOKE_USER)")
    if args.step != "cleanup" and not args.channel:
        parser.error("--channel is required (or set SMOKE_CHANNEL)")
    # Checked up front: this used to surface as `not_authed` from Slack on the
    # opening banner, which reads like a channel problem rather than a missing
    # token.
    if args.step in ("run", "timed") and not args.token:
        parser.error("no Slack token: pass --token, export SLACK_TOKEN, or put "
                     "it in .env")

    STEPS[args.step](args)


if __name__ == "__main__":
    main()
