"""How much Union Buddy gets used, in totals.

    ./check usage        the last 30 days
    ./check usage 7      the last 7

One Firestore document a day holding nothing but numbers: how many questions,
from which plant, in which language, about which sections. There is no row
for a question or a person, so there is nothing here to trace back to one.
Sections and plants are counted apart for the same reason.

A browser that has turned counting off sends X-Not-Counted, and main.py
leaves it out of these too.
"""
import os
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("America/Detroit")
COLLECTION = os.environ.get("USAGE_COLLECTION", "usage")
# What the page's own list can send. The plant arrives from the browser, so
# anything else is a stranger's typing and must not become a field name.
PLANTS = {
    "sterling-heights", "warren-truck", "jefferson-north", "mack", "toledo",
    "warren-stamping", "sterling-stamping", "kokomo-casting", "kokomo",
    "belvidere", "trenton", "dundee", "toledo-machining", "other"}
MAX_NAME = 120


def add(db, day, *what, plant=None, language=None, sections=()):
    """Add one to each of `what` on `day`, and to the breakdowns given."""
    from google.cloud.firestore_v1 import Increment
    one = Increment(1)
    row = {"day": day.isoformat(), **{name: one for name in what}}
    if plant is not None:
        row["plants"] = {plant if plant in PLANTS
                         else "other" if plant else "not picked": one}
    if language:
        row["languages"] = {language: one}
    names = {s[:MAX_NAME] for s in sections if s}
    if names:
        row["sections"] = {name: one for name in names}
    # Short, and never retried: a member is waiting for their answer.
    db.collection(COLLECTION).document(day.isoformat()).set(
        row, merge=True, retry=None, timeout=3)


def total(rows):
    """Every day's numbers added up, breakdowns included."""
    out = Counter()
    for row in rows:
        for key, value in row.items():
            if isinstance(value, dict):
                out.setdefault(key, Counter()).update(value)
            elif isinstance(value, int):
                out[key] += value
    return out


def report(rows, ratings, first, last, out=print):
    t = total(rows)
    busy = sum(1 for r in rows if r.get("questions"))
    out(f"\n  {first:%b} {first.day} to {last:%b} {last.day}\n")
    for label, value in (
            ("Questions", t["questions"]),
            ("  with no section to point to", t["unsourced"]),
            ("  that failed", t["failed"]),
            ("  days with at least one", busy),
            ("Food trucks and podcast asks", t["updates"]),
            ("My time off opened", t["time_off"]),
            ("Pay stubs checked", t["stubs"]),
            ("Who do I call, opened or asked", t["contacts"]),
            ("Said it helped", ratings["up"]),
            ("Said it was not right", ratings["down"])):
        out(f"  {label:<34}{value:>6}")
    for title, key, most in (("By plant", "plants", 20),
                             ("By language", "languages", 5),
                             ("Asked about most", "sections", 10)):
        counts = t.get(key)
        if not counts:
            continue
        out(f"\n  {title}")
        for name, n in sorted(counts.items(), key=lambda x: (-x[1], x[0]))[:most]:
            out(f"  {n:>5}  {name if len(name) <= 50 else name[:47] + '...'}")
    out("")


def main(argv, db=None, today=None, out=print):
    if len(argv) > 1 or (argv and not argv[0].isdigit()) or argv == ["0"]:
        out(__doc__.split("\n\n")[1])
        return 2
    days = int(argv[0]) if argv else 30
    if db is None:
        from google.cloud import firestore
        db = firestore.Client()
    last = today or datetime.now(ZONE).date()
    first = last - timedelta(days=days - 1)

    def inside(day):
        return first <= day <= last
    rows = [r for r in (d.to_dict() or {}
                        for d in db.collection(COLLECTION).stream())
            if inside(date.fromisoformat(r["day"]))]
    ratings = Counter()
    for doc in db.collection(
            os.environ.get("FEEDBACK_COLLECTION", "feedback")).stream():
        row = doc.to_dict() or {}
        made = row.get("createdAt")
        if (isinstance(made, datetime)
                and inside(made.astimezone(ZONE).date())):
            ratings[row.get("rating")] += 1
    report(rows, ratings, first, last, out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
