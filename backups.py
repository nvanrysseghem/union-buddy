"""Is a copy of the database being made every night?  ./check backups

Google makes the copies; this only looks. One command turns them on, once:

    gcloud firestore backups schedules create --database='(default)' \\
      --recurrence=daily --retention=14d

Fourteen days, and not the fourteen weeks Google allows, because a copy also
holds what members were told is deleted: chat posts after 30 days, reports
after 180. The Privacy page says two weeks more. Change one and change both.
"""
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("America/Detroit")
DATABASE = "(default)"
KEEP_DAYS = 14
TURN_ON = __doc__.split("\n\n")[2]


def gcloud(*args):
    got = subprocess.run(["gcloud", "firestore", "backups", *args,
                          "--format=json"], capture_output=True, text=True)
    if got.returncode:
        raise RuntimeError(got.stderr.strip() or "gcloud failed")
    return json.loads(got.stdout or "[]")


def when(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def main(ask=gcloud, now=None, out=print):
    now = now or datetime.now(timezone.utc)
    try:
        schedules = ask("schedules", "list", f"--database={DATABASE}")
        copies = [b for b in ask("list")
                  if b.get("database", "").endswith(f"/{DATABASE}")]
    except (OSError, ValueError, RuntimeError) as e:
        out(f"  Could not look: {e}")
        return 1
    daily = [s for s in schedules if "dailyRecurrence" in s]
    if not daily:
        out("  Backups are not turned on. This turns them on, once:\n")
        out(TURN_ON)
        return 1
    ready = sorted((when(b["snapshotTime"]) for b in copies
                    if b.get("state") == "READY"), reverse=True)
    if ready and now - ready[0] < timedelta(days=3):
        last = ready[0].astimezone(ZONE)
        out(f"  Working. {len(ready)} cop{'y' if len(ready) == 1 else 'ies'}, "
            f"the last one {last:%A, %b} {last.day}.")
        return 0
    if not ready and now - when(daily[0]["createTime"]) < timedelta(days=2):
        out("  Turned on. The first copy should be here within a day.")
        return 0
    out("  Turned on, but there is no copy from the last 3 days.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
