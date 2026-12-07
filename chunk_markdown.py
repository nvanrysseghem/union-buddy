#!/usr/bin/env python3
"""
Split the contract Markdown into retrieval chunks with citation breadcrumbs.

    python chunk_markdown.py contract.md -o chunks.json

Each chunk carries the heading path it came from, so the bot can say
"Article 12, Section 3" instead of just quoting text at someone.

The output feeds straight into the embedding step from the migration runbook.
"""

import argparse
import json
import re
import sys
from pathlib import Path

HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
PAGE = re.compile(r"^<!--\s*page\s+(\d+)\s*-->$")
SEPARATOR = re.compile(r"^\|[\s:|-]+\|$")
BLANK_ROW = re.compile(r"^\|(?:\s*\|)+$")

# Rough token estimate: English prose runs about 4 characters per token.
CHARS_PER_TOKEN = 4


def parse(md_text: str):
    """Yield (heading_path, page, paragraph) for every paragraph.

    A table is yielded whole. Rows are meaningless apart from their header
    and from each other: the holiday schedule is 94 rows covering six
    contract years, and split across chunks a question about this year
    retrieves the slice holding some other year, with the heading and the
    citation looking equally right either way.
    """
    path = []
    page = None
    table = []
    table_page = None      # the page the table STARTED on

    def pending():
        """Emit any table rows collected so far, as one paragraph."""
        if table:
            rows = "\n".join(table)
            table.clear()
            return rows
        return None

    for raw in md_text.splitlines():
        line = raw.strip()

        if line.startswith("|"):
            if not table:
                # Cite where a table begins, not where it ends. A table that
                # runs across three pages is yielded once the page after it
                # has been reached, so recording the current page sends a
                # member two pages past the row they asked about.
                table_page = page
            if SEPARATOR.match(line) and len(table) > 1:
                # A table running across a page break is re-emitted with a
                # fresh header on the next page. That is one table to a
                # reader, so drop the repeated header and keep collecting
                # rather than start a second fragment.
                if BLANK_ROW.match(table[-1]):
                    table.pop()
                continue
            table.append(line)
            continue

        # A blank line or a page marker does not end a table. Contract
        # tables run across page breaks, and treating the marker as the end
        # is what split the holiday schedule into year-sized fragments.
        if not line:
            continue

        pm = PAGE.match(line)
        if pm:
            page = int(pm.group(1))
            continue

        rows = pending()
        if rows:
            yield list(path), table_page if table_page is not None else page, rows
            table_page = None

        hm = HEADING.match(line)
        if hm:
            level = len(hm.group(1))
            path = path[: level - 1]
            while len(path) < level - 1:
                path.append("")
            path.append(hm.group(2).strip())
            continue

        yield list(path), page, line

    rows = pending()
    if rows:
        yield list(path), table_page if table_page is not None else page, rows


def group(paragraphs, target_tokens: int, overlap_tokens: int):
    """Pack paragraphs into chunks, splitting on heading changes."""
    target = target_tokens * CHARS_PER_TOKEN
    overlap = overlap_tokens * CHARS_PER_TOKEN

    chunks = []
    current = []
    current_path = None
    current_page = None

    def flush():
        if not current:
            return
        body = "\n\n".join(current)
        chunks.append({
            "heading_path": current_path or [],
            "page": current_page,
            "body": body,
        })

    for path, page, para in paragraphs:
        # A heading change always starts a new chunk: never let a chunk
        # straddle two articles, or the citation on it is a lie.
        if current_path is not None and path != current_path:
            flush()
            current = []
            current_path = None

        if current_path is None:
            current_path = path
            current_page = page

        prospective = sum(len(p) for p in current) + len(para)
        if current and prospective > target:
            flush()
            # carry the tail of the previous chunk for context
            tail, size = [], 0
            for p in reversed(current):
                if size + len(p) > overlap:
                    break
                tail.insert(0, p)
                size += len(p)
            current = tail
            current_page = page

        current.append(para)

    flush()
    return chunks


# The embedding model refuses anything over 8192 tokens, and one oversized
# chunk fails the whole batch. approx_tokens is chars//4, which is wildly
# optimistic for dense or malformed text, so the real guard is a character
# ceiling well under the limit: even at a pessimistic 2 chars per token this
# stays inside it.
MAX_CHUNK_CHARS = 14000


def split_oversize(text: str, limit: int = MAX_CHUNK_CHARS):
    """Break a chunk that no single paragraph boundary could rescue."""
    if len(text) <= limit:
        return [text]
    out, rest = [], text
    while len(rest) > limit:
        cut = rest.rfind(" ", 0, limit)
        if cut <= 0:
            cut = limit
        out.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    if rest:
        out.append(rest)
    return out


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "doc"


def finalize(chunks, source: str):
    """Add ids and prepend the breadcrumb to the embedded text."""
    # Ids are scoped to the source document. They become Firestore document
    # ids, so a bare running counter means the second book loaded overwrites
    # the first one chunk for chunk — same ids, different text, no error.
    prefix = slugify(source)
    expanded = []
    for c in chunks:
        parts = split_oversize(c["body"])
        for part in parts:
            d = dict(c)
            d["body"] = part
            expanded.append(d)
    chunks = expanded

    out = []
    for i, c in enumerate(chunks):
        crumb = " > ".join(p for p in c["heading_path"] if p)
        # The breadcrumb goes INTO the embedded text. A question about
        # "overtime in Article 12" should match on the heading too.
        text = f"{crumb}\n\n{c['body']}" if crumb else c["body"]
        out.append({
            "id": f"{prefix}-{i:05d}",
            "text": text,
            "citation": crumb or source,
            "heading_path": c["heading_path"],
            "page": c["page"],
            "source": source,
            "approx_tokens": len(text) // CHARS_PER_TOKEN,
        })
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("markdown", type=Path)
    ap.add_argument("-o", "--out", type=Path, default=Path("chunks.json"))
    ap.add_argument("--target-tokens", type=int, default=400,
                    help="aim for this many tokens per chunk (default 400)")
    ap.add_argument("--overlap-tokens", type=int, default=60,
                    help="carry this much of the previous chunk (default 60)")
    ap.add_argument("--source", default=None,
                    help="label stored on every chunk (default: the filename)")
    args = ap.parse_args()

    if not args.markdown.exists():
        sys.exit(f"No such file: {args.markdown}")

    source = args.source or args.markdown.stem
    md_text = args.markdown.read_text(encoding="utf-8")

    chunks = finalize(
        group(parse(md_text), args.target_tokens, args.overlap_tokens),
        source,
    )

    args.out.write_text(json.dumps(chunks, indent=2, ensure_ascii=False),
                        encoding="utf-8")

    sizes = [c["approx_tokens"] for c in chunks]
    uncited = sum(1 for c in chunks if not c["heading_path"])

    print(f"Wrote {args.out}")
    print(f"  {len(chunks)} chunks")
    if sizes:
        print(f"  tokens: min {min(sizes)}, median {sorted(sizes)[len(sizes)//2]}, "
              f"max {max(sizes)}")
    if uncited:
        print(f"  WARNING: {uncited} chunk(s) have no heading path and will cite "
              f"only '{source}'. Tune the heading patterns in pdf_to_markdown.py.")

    print("\n  Spot-check three chunks before you embed anything:")
    for c in chunks[: min(3, len(chunks))]:
        print(f"\n  [{c['id']}] {c['citation']}")
        print(f"    {c['text'][:160].replace(chr(10), ' ')}...")


if __name__ == "__main__":
    main()
