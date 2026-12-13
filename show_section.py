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


def without_breadcrumb(text, citation):
    """Chunk text carries its citation prepended, for embedding.

    Useful to the vector search and noise to a person reading: it
    repeats the book, the heading and the section title at the top of
    every chunk of that section, which is both the first 160 characters
    of any preview and a false hit for any grep on a word from the
    title.
    """
    body = text
    if citation and body.startswith(citation):
        body = body[len(citation):]
    return body.lstrip("\n ")


def main_(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("number", help="section number, e.g. 79")
    ap.add_argument("--file", default="chunks.json")
    ap.add_argument("--grep", default="",
                    help="regex: say which chunk of the section holds it")
    ap.add_argument("--chars", type=int, default=400,
                    help="how much of each chunk to print (0 for all)")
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
    hits = 0
    for i, c in enumerate(mine, 1):
        text = c.get("text", "")
        body = without_breadcrumb(text, c.get("citation") or "")
        mark = "  <-- what following fetches" if i == 1 else ""
        print(f"--- {i}/{len(mine)}  {len(text)} chars{mark}")
        print(f"    {(c.get('citation') or '')[:90]}")
        print(f"    {body[:args.chars or None].strip()}")
        if pattern:
            # The body only. Searching the whole text matches the
            # breadcrumb, which repeats the section title in every
            # chunk -- so a grep for "transfer" in (66) Transfer of
            # Employees reported a hit in all three and showed the
            # heading back instead of the rule.
            for found in list(pattern.finditer(body))[:3]:
                hits += 1
                start = max(0, found.start() - 120)
                print(f"\n    *** /{args.grep}/ "
                      f"...{body[start:found.end() + 220]}...")
        print()

    if pattern and not hits:
        print(f"/{args.grep}/ is in no chunk of section ({want}) "
              f"outside its breadcrumb.")
    return 0


if __name__ == "__main__":
    sys.exit(main_())
