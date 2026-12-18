#!/usr/bin/env python3
"""Find which section of which book actually contains a phrase.

Plain text search over the chunk files. No embeddings, no API calls, no
Firestore, no cost. This answers a different question from retrieval: not
"what does the model think is relevant" but "where do these words appear",
which is what you want when a search result looks wrong and you need to know
whether the right section exists at all before blaming the ranking for
missing it.

    python3 find_text.py "vacation entitlement"
    python3 find_text.py "paid absence allowance" --source National
    python3 find_text.py "weeks of vacation|vacation weeks" --regex

Hits are grouped by section and ranked by how often the phrase appears
there, so the section that is really about the subject comes first.
"""

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path


def chunks(books: Path):
    files = sorted(books.glob("*.chunks.json"))
    if not files:
        sys.exit(f"No chunk files in {books}/. Run ./load-benefit-books.sh first.")
    for f in files:
        with open(f) as fh:
            yield from json.load(fh)


def body_of(chunk):
    """The contract text, without the breadcrumb prepended for embedding."""
    text = chunk.get("text") or ""
    crumb = chunk.get("citation") or ""
    if crumb and text.startswith(crumb):
        text = text[len(crumb):]
    return text.strip()


def show_sections(args, pat):
    """Print the chunks of every section whose heading matches.

    Retrieval ranks by what a question means; this ignores meaning and goes
    by the heading, so a section that never comes back can still be read.
    """
    found = defaultdict(list)
    for c in chunks(args.books):
        if args.source and args.source.lower() not in c["source"].lower():
            continue
        if pat.search(c.get("citation") or ""):
            found[(c["source"], c["citation"])].append(c)

    if not found:
        print(f"No section heading matches {args.phrase!r}.")
        return 1

    for (source, citation), cs in sorted(found.items()):
        trail = citation
        if trail.startswith(source):
            trail = trail[len(source):].lstrip(" >") or source
        print(f"=== {source} > {trail}")
        print(f"    {len(cs)} chunk(s)\n")
        for c in sorted(cs, key=lambda c: (c.get("page") or 0, c["id"])):
            text = body_of(c)
            print(f"  --- p{c.get('page')}  ({len(text)} chars)  {c['id']}")
            for line in text.splitlines():
                print(f"      {line}")
            print()
    return 0


def show_orphans(args):
    """Chunks too small to answer anything, grouped by where they sit.

    (95) Holidays Designated began with a 36-character chunk holding
    the heading "(a)--The holidays are designated as:" and nothing
    else, because the chunker split the heading from its own table.
    Anything that fetches "the start of (95)" therefore got a title.
    On 17 December that was the floor, and a member asking which
    holidays they get was told the contract does not say.

    Where the short chunk sits is the whole question, so this sorts
    them:

      LEADS   first chunk of a section that has more. The (95) shape.
              Every opening-chunk fetch in the codebase gets this and
              nothing else, so these are the dangerous ones.
      ALONE   the section is nothing but this. Retrieval can match it
              and come back with a heading; there is no rest to get.
      inside  short chunk later in a section -- a signature block, a
              stray line. Wasteful, not dangerous. Counted, not listed.
    """
    by_section = defaultdict(list)
    for c in chunks(args.books):
        if args.source and args.source.lower() not in c["source"].lower():
            continue
        by_section[(c["source"], c.get("citation") or "")].append(c)

    leads, alone, inside = [], [], 0
    total = sum(len(v) for v in by_section.values())
    for (source, citation), cs in by_section.items():
        # Chunk ids are zero-padded and sequential, so sorting them
        # puts the section back in document order.
        ordered = sorted(cs, key=lambda c: c["id"])
        for position, c in enumerate(ordered):
            if len(body_of(c)) > args.orphans:
                continue
            if len(ordered) == 1:
                alone.append((source, citation, c))
            elif position == 0:
                leads.append((source, citation, c, len(ordered)))
            else:
                inside += 1

    short = len(leads) + len(alone) + inside
    if not short:
        print(f"No chunk is {args.orphans} characters or shorter "
              f"(of {total}).")
        return 0

    def trail(source, citation):
        return (citation[len(source):].lstrip(" >")
                if citation.startswith(source) else citation) or source

    print(f"{short} chunk(s) of {total} are {args.orphans} characters or "
          f"shorter.\n")

    print(f"LEADS -- {len(leads)} section(s) whose FIRST chunk is this "
          f"short.\nEvery 'opening chunk' fetch gets a fragment and "
          f"stops. This is the (95) bug.\n")
    for source, citation, c, parts in sorted(
            leads, key=lambda x: (x[0], x[1])):
        print(f"  {source} > {trail(source, citation)}")
        print(f"    p{c.get('page')}  {len(body_of(c)):4} chars  "
              f"of {parts} chunk(s)  {c['id']}")
        print(f"    {body_of(c)[:90]!r}")
    print()

    print(f"ALONE -- {len(alone)} section(s) that are nothing but a "
          f"fragment.\nThere is no rest of the section to reach.\n")
    for source, citation, c in sorted(alone, key=lambda x: (x[0], x[1])):
        print(f"  {source} > {trail(source, citation)}")
        print(f"    p{c.get('page')}  {len(body_of(c)):4} chars  {c['id']}")
        print(f"    {body_of(c)[:90]!r}")
    print()

    print(f"inside -- {inside} short chunk(s) later in a section "
          f"(signatures, stray lines). Wasteful, not dangerous.")
    return 0


def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("phrase", nargs="?", default="",
                    help="text to look for (case-insensitive); "
                         "not needed with --orphans")
    ap.add_argument("--books", type=Path, default=Path("books"))
    ap.add_argument("--source", default=None,
                    help="only search this book (substring of its name)")
    ap.add_argument("--regex", action="store_true",
                    help="treat the phrase as a regular expression")
    ap.add_argument("--citation", action="store_true",
                    help="match the phrase against section headings instead "
                         "of the text, and print those sections whole-ish. "
                         "For reading a section retrieval refuses to return.")
    ap.add_argument("--orphans", type=int, nargs="?", const=120,
                    default=None, metavar="CHARS",
                    help="ignore the phrase and list chunks this short "
                         "or shorter (default 120), grouped by section. "
                         "A section whose first chunk is a bare heading "
                         "makes every 'opening chunk' fetch useless.")
    ap.add_argument("--sections", type=int, default=8,
                    help="how many sections to show (default 8)")
    ap.add_argument("--snippets", type=int, default=1,
                    help="snippets per section (default 1)")
    args = ap.parse_args()

    try:
        pat = re.compile(args.phrase if args.regex else re.escape(args.phrase),
                         re.IGNORECASE)
    except re.error as e:
        sys.exit(f"Bad regex: {e}")

    if args.orphans is not None:
        return show_orphans(args)

    if not args.phrase:
        sys.exit("Give a phrase to search for, or use --orphans.")

    if args.citation:
        return show_sections(args, pat)

    groups, total, searched = defaultdict(list), 0, 0
    for c in chunks(args.books):
        if args.source and args.source.lower() not in c["source"].lower():
            continue
        searched += 1
        body = body_of(c)
        hits = list(pat.finditer(body))
        if hits:
            total += len(hits)
            groups[(c["source"], c["citation"])].append((c["page"], body, hits))

    if not searched:
        sys.exit(f"No book matched --source {args.source!r}.")

    if not groups:
        print(f"No hit for {args.phrase!r} in {searched} chunks.")
        print("The words are not there. That is not the same as the subject")
        print("being missing -- the books may call it something else.")
        return 1

    print(f"{total} hit(s) for {args.phrase!r} across {len(groups)} section(s)\n")

    ranked = sorted(groups.items(),
                    key=lambda kv: -sum(len(h) for _, _, h in kv[1]))
    for (source, citation), entries in ranked[:args.sections]:
        pages = sorted({p for p, _, _ in entries if p is not None})
        where = ""
        if pages:
            where = f"p. {pages[0]}"
            if pages[-1] != pages[0]:
                where += f"-{pages[-1]}"
        n = sum(len(h) for _, _, h in entries)
        # The citation already opens with the book's name.
        trail = citation
        if trail.startswith(source):
            trail = trail[len(source):].lstrip(" >") or source
        print(f"=== {source} > {trail}")
        print(f"    {where}   {n} hit(s) in {len(entries)} chunk(s)")
        for page, body, hits in entries[:args.snippets]:
            m = hits[0]
            lo, hi = max(0, m.start() - 120), min(len(body), m.end() + 240)
            snip = body[lo:hi].replace("\n", " ")
            print(f"    {'...' if lo else ''}{snip}{'...' if hi < len(body) else ''}")
        print()

    if len(ranked) > args.sections:
        print(f"...and {len(ranked) - args.sections} more section(s). "
              f"Raise --sections to see them.")
    return 0


def _quiet_pipe(run):
    """Piping into head closes stdout early. That is not an error."""
    import os
    try:
        return run()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0


if __name__ == "__main__":
    sys.exit(_quiet_pipe(main))
