#!/usr/bin/env python3
"""Read a stretch of a book as the index holds it.

    python3 show_pages.py 103 108 "Exhibit B"

find_text.py finds a phrase; --citation reads a named section. Neither
helps when a section turns out to be a heading with nothing under it and
the question is which heading the missing content ended up filed under.
This prints every chunk in a page range with its citation and size, in
page order, so a stretch of the book can be read the way the index has it
rather than the way the paper book does.
"""

import json
import os
import sys
from pathlib import Path


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__.strip())
    lo, hi = int(sys.argv[1]), int(sys.argv[2])
    src = sys.argv[3] if len(sys.argv) > 3 else ""

    rows = []
    for f in sorted(Path("books").glob("*.chunks.json")):
        with open(f) as fh:
            for c in json.load(fh):
                if src and src.lower() not in c["source"].lower():
                    continue
                page = c.get("page")
                if page is not None and lo <= page <= hi:
                    rows.append(c)

    if not rows:
        where = f" of {src}" if src else ""
        print(f"No chunks on pages {lo}-{hi}{where}.")
        return 1

    rows.sort(key=lambda c: (c["page"], c["id"]))
    for c in rows:
        trail = c["citation"]
        if trail.startswith(c["source"]):
            trail = trail[len(c["source"]):].lstrip(" >") or c["source"]
        text = c["text"]
        if c["citation"] and text.startswith(c["citation"]):
            text = text[len(c["citation"]):]
        text = " ".join(text.split())
        print(f"p{c['page']:<4} [{len(text):>5} ch] {trail[:88]}")
        print(f"           {text[:190]}")
        print()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        # Piping into head closes stdout early. That is not an error.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(0)
