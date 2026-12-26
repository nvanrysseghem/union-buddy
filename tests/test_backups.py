"""./check backups, with Google's answers made up."""
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import backups

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 30, 15, tzinfo=timezone.utc)
DB = "projects/p/databases/(default)"


def ago(**k):
    return (NOW - timedelta(**k)).strftime("%Y-%m-%dT%H:%M:%S.123456Z")


def plan(**k):
    return {"name": f"{DB}/backupSchedules/1", "createTime": ago(**k),
            "dailyRecurrence": {}, "retention": "1209600s"}


def copy(state="READY", db=DB, **k):
    return {"database": db, "state": state, "snapshotTime": ago(**k)}


def run(schedules, copies):
    said = []

    def ask(*args):
        return schedules if args[0] == "schedules" else copies
    return backups.main(ask, NOW, said.append), "\n".join(said)


def test_working():
    code, said = run([plan(days=30)], [copy(days=2), copy(hours=9), copy(days=1)])
    assert code == 0 and "3 copies, the last one Wednesday, Dec 30" in said
    assert "1 copy," in run([plan(days=30)], [copy(hours=9)])[1]


def test_not_turned_on_says_how():
    code, said = run([], [])
    assert code == 1 and "gcloud firestore backups schedules create" in said
    # Weekly is somebody else's plan, not the one the page describes.
    assert run([{"weeklyRecurrence": {}, "createTime": ago(days=1)}], [])[0] == 1


def test_the_first_day_is_not_an_alarm():
    code, said = run([plan(hours=5)], [])
    assert code == 0 and "within a day" in said


@pytest.mark.parametrize("copies", [
    [], [copy(days=4)], [copy("CREATING", hours=1)],
    [copy(db="projects/p/databases/restored", hours=1)]])
def test_a_plan_that_makes_no_copies_is_an_alarm(copies):
    code, said = run([plan(days=30)], copies)
    assert code == 1 and "no copy from the last 3 days" in said


def test_not_being_able_to_look_is_not_a_clean_bill():
    def ask(*args):
        raise RuntimeError("PERMISSION_DENIED")
    said = []
    assert backups.main(ask, NOW, said.append) == 1
    assert "PERMISSION_DENIED" in said[0]


def test_the_privacy_page_says_how_long_a_copy_is_kept():
    page = " ".join(re.sub(r"<[^>]+>", " ", (
        ROOT / "unionbuddy.app" / "index.html").read_text()).split())
    assert f"--retention={backups.KEEP_DAYS}d" in backups.TURN_ON
    assert f"deleted after {backups.KEEP_DAYS} days" in page
    assert f"for up to {backups.KEEP_DAYS} days more" in page
