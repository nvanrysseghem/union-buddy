"""What members said about the answers, from "Was this right?" on the site.

    ./check feedback              the ones nobody has dealt with
    ./check feedback k3fz         one of them, with the whole answer
    ./check feedback done k3fz    dealt with, stop listing it
    ./check feedback --all        dealt-with ones too

A report carries no name and no address, only what the member chose to send,
and the site deletes it after 180 days. That is why this prints and keeps
nothing: ./check gives every other mode a log file, and a log would outlive
what it copied.

Wrapped for a phone, which is where it gets read.
"""
import os
import sys
import textwrap
from datetime import datetime
from zoneinfo import ZoneInfo

WIDTH = 58
ZONE = ZoneInfo("America/Detroit")
USAGE = __doc__.split("\n\n")[1]


def store():
    from google.cloud import firestore
    return firestore.Client().collection(
        os.environ.get("FEEDBACK_COLLECTION", "feedback"))


def clean(text):
    """A stranger typed this, so nothing in it may drive the terminal."""
    return "".join(c for c in str(text or "")
                   if c == "\n" or c.isprintable()).strip()


def wrap(text, indent="    ", limit=None):
    text = clean(text)
    if limit and len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + " ..."
    return "\n".join(
        textwrap.fill(line, WIDTH, initial_indent=indent,
                      subsequent_indent=indent) if line.strip() else ""
        for line in text.splitlines())


def load(collection):
    """Every report, newest first, each with a short name to type."""
    rows = []
    for doc in collection.stream():
        row = doc.to_dict() or {}
        row["id"] = doc.id
        rows.append(row)
    rows.sort(key=lambda r: str(r.get("createdAt") or ""), reverse=True)
    # Case is dropped, because these get typed on a phone. Four letters,
    # or as many as it takes to tell every report apart.
    ids = [r["id"].lower() for r in rows]
    size = next((n for n in range(4, 21)
                 if len({i[:n] for i in ids}) == len(ids)), 20)
    for row in rows:
        row["short"] = row["id"].lower()[:size]
    return rows


def day(row):
    made = row.get("createdAt")
    return (f"{made.astimezone(ZONE):%b} {made.astimezone(ZONE).day}"
            if isinstance(made, datetime) else "no date")


def show(row, whole=False, out=print):
    where = clean(row.get("plant")) or "no plant"
    done = "  (dealt with)" if row.get("handled") else ""
    out(f"  {row['short']}   {day(row)}   {where}{done}")
    out(wrap("Asked: " + clean(row.get("question"))))
    said = clean(row.get("comment"))
    out(wrap("Said: " + (said or "not right, and nothing more")))
    out(wrap("Answer: " + clean(row.get("answer")),
             limit=None if whole else 220))
    out("")


def find(rows, name, out=print):
    hits = [r for r in rows if r["id"].lower().startswith(name.lower())]
    if len(hits) == 1:
        return hits[0]
    out(f"  {'No report' if not hits else 'More than one report'} "
        f"starts with '{clean(name)}'.")
    return None


def main(argv, collection=None, out=print):
    if any(a in ("-h", "--help") for a in argv):
        out(USAGE)
        return 0
    everything = "--all" in argv
    argv = [a for a in argv if a != "--all"]
    collection = collection or store()
    rows = load(collection)

    if argv and argv[0] == "done":
        if len(argv) != 2:
            out(USAGE)
            return 2
        row = find(rows, argv[1], out)
        if not row:
            return 1
        collection.document(row["id"]).update({"handled": True})
        out(f"  {row['short']} is marked as dealt with.")
        return 0
    if len(argv) > 1:
        out(USAGE)
        return 2
    if argv:
        row = find(rows, argv[0], out)
        if not row:
            return 1
        show(row, whole=True, out=out)
        return 0

    wrong = [r for r in rows if r.get("rating") == "down"]
    waiting = [r for r in wrong if not r.get("handled")]
    helped = sum(r.get("rating") == "up" for r in rows)
    out(f"\n  {len(waiting)} to look at, {len(wrong) - len(waiting)} dealt "
        f"with, {helped} said it helped\n")
    listed = wrong if everything else waiting
    for row in listed:
        show(row, out=out)
    if listed:
        name = listed[0]["short"]
        out(f"  ./check feedback {name}        the whole answer")
        out(f"  ./check feedback done {name}   dealt with")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
