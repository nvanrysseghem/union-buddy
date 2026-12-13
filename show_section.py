"""Print every chunk of one section, and say which one a reference lands on.

read_index() keys a section on the first chunk that opens it:

    "a chunk that merely continues a section keeps the same key, so
     first one wins and the reference lands on the section's start"

That is fine when a section is one chunk. When it is three, following a
cross-reference to it fetches the opening and nothing else -- so a rule
living in part (c) is unreachable by following, however many sections
point at it.

This reads chunks.json straight off disk, so it costs nothing and needs
no credentials.

    ./check section 79
    ./check section 79 --grep 'full week'
"""
import argparse
import json
import re
import sys

SECTION_KEY = re.compile(r"\((\d{1,3})\)")       # same as main.py


def main_(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("number", help="section number, e.g. 79")
    ap.add_argument("--file", default="chunks.json")
    ap.add_argument("--grep", default="",
                    help="regex: say which chunk of the section holds it")
    args = ap.parse_args(argv)

    want = args.number.strip("()")
    try:
        chunks = json.load(open(args.file))
    except FileNotFoundError:
        print(f"{args.file} is not here. Run the loader, or pass --file.")
        return 1

    # The section a chunk belongs to is its deepest breadcrumb, the same
    # way read_index() reads it.
    mine = []
    for c in chunks:
        crumbs = [p.strip() for p in (c.get("citation") or "").split(">")]
        if len(crumbs) < 2:
            continue
        found = SECTION_KEY.match(crumbs[-1])
        if found and found.group(1) == want:
            mine.append(c)

    if not mine:
        print(f"No chunk opens or continues section ({want}).")
        return 1

    print(f"\nSection ({want}) is {len(mine)} chunk(s).")
    print("A followed reference fetches only the first.\n")

    pattern = re.compile(args.grep, re.I) if args.grep else None
    for i, c in enumerate(mine, 1):
        text = c.get("text", "")
        mark = "  <-- what following fetches" if i == 1 else ""
        print(f"--- {i}/{len(mine)}  {len(text)} chars{mark}")
        print(f"    {(c.get('citation') or '')[:90]}")
        print(f"    {text[:160].strip()!r}")
        if pattern and pattern.search(text):
            where = pattern.search(text)
            print(f"    *** /{args.grep}/ IS HERE: "
                  f"...{text[max(0, where.start()-90):where.end()+90]}...")
        print()

    if pattern and not any(pattern.search(c.get("text", "")) for c in mine):
        print(f"/{args.grep}/ is in no chunk of section ({want}).")
    return 0


if __name__ == "__main__":
    sys.exit(main_())
