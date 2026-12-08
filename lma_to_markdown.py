#!/usr/bin/env python3
"""
Turn the UAW-FCA "Letters, Memoranda and Agreements" book into Markdown.

    python3 lma_to_markdown.py LMA.pdf -o lma.md --report

Why this is not pdf_to_markdown.py
----------------------------------
The national agreement numbers its SECTIONS, and a line starting "(104)" is
reliably a heading. This book numbers its LETTERS, and its body text is full
of cross-references to the agreement's sections. When a sentence wraps so
that one of those lands at the start of a line:

    ...the Benefit Plans Representative shall function under Section
    (86) or Section (87) of the National Production and Maintenance...

a pattern match sees a heading and splits the letter in half. There are 37
such lines in this book, and the damage is invisible afterwards: the text
still reads fine, it is just filed under the wrong letter.

So headings are not guessed. The book carries its own LETTERS BY NUMBER
index, and that index is the authority: a "(N)" line is a heading only if
the index lists letter N, the line sits where the index says it does, and
its text matches the title the index gives. The heading written out is the
index's title, which also repairs titles that wrap onto a second line.
"""

import argparse
import difflib
import io
import json
import re
import sys
from pathlib import Path

try:
    import pdfplumber
except ImportError:
    sys.exit("pip install pdfplumber")

try:
    import pypdf
except ImportError:
    pypdf = None

NUMBERED = re.compile(r"^\s*\((\d{1,3})\)\s+(\S.*)$")
SUBCLAUSE = re.compile(r"^\s*(\(?[a-z0-9]{1,3}[.)])\s+\S")
INDEX_ROW = re.compile(r"^\s*(\d{1,3})\*?\s+(.+?)\s*\.{3,}\s*(\d{1,3})\s*$")
ADDRESSEE = re.compile(r"^(International Union|Attention|Dear|Mr\.|Mrs\.|Ms\.|Sincerely|Accepted)")
DATELINE = re.compile(r"^\s*(January|February|March|April|May|June|July|August|"
                      r"September|October|November|December)\s+\d{1,2},\s+\d{4}\s*$")
PAGE_NOISE = re.compile(r"^\s*\d{1,3}\s*$")
TITLE_MATCH = 0.60
PAGE_SLACK = 2
INDENT_PT = 6.0     # a first line sits this far right of the body margin
ENDS_SENTENCE = re.compile(r"[.:;!?\u201d\u2019)_\]]\s*$")
NEW_THOUGHT = re.compile(r"^\s*(\(?[A-Za-z0-9]{1,3}[.)]\s|\u2022|\u2013|\u2014)")


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


ROTATED_NOTE = ("_[A landscape table on this page of the printed book is not "
                "included: it is rotated in the PDF and cannot be extracted "
                "reliably. Check the printed book.]_")

# Cheap check that recovered text is English rather than interleaved rubbish.
# Clean prose runs 8-25% of these; scrambled text barely registers.
COMMON = {"the", "and", "will", "in", "of", "to", "for", "with", "a", "is",
          "be", "new", "through", "continue", "from", "by", "or", "that",
          "shall", "this", "are", "on", "at", "as"}


def looks_scrambled(text: str) -> bool:
    tokens = re.findall(r"[A-Za-z]+", text.lower())
    if len(tokens) < 40:
        return False
    hits = sum(1 for t in tokens if t in COMMON)
    return (hits / len(tokens)) < 0.06


def upright_copy(pdf_path, index: int):
    """One landscape page turned upright, with redrawn characters removed.

    The rotated pages carry real content -- plant-by-plant investment
    commitments -- so turning the page and reading it is better than
    dropping it. Fake bold is drawn by stamping each glyph twice a
    fraction of a point apart, which extraction reads as doubled letters
    ("JJooiinntt VVeennttuurree"), so near-identical characters collapse
    to one.
    """
    if pypdf is None:
        return None
    try:
        reader = pypdf.PdfReader(str(pdf_path))
        writer = pypdf.PdfWriter()
        page = reader.pages[index]
        page.rotate(90)
        writer.add_page(page)
        buf = io.BytesIO()
        writer.write(buf)
        buf.seek(0)
        turned = pdfplumber.open(buf).pages[0]
    except Exception:
        return None

    seen, keep = set(), set()
    for c in turned.chars:
        key = (c["text"], round(c["x0"] / 2.0), round(c["top"] / 2.0))
        if key in seen:
            continue
        seen.add(key)
        keep.add(id(c))
    return turned.filter(
        lambda o: o.get("object_type") != "char" or id(o) in keep)


def read_page_lines(page, pdf_path=None, index=None):
    """Lines with their left edge, plus whether each starts a paragraph.

    These books indent the first line of a paragraph instead of leaving a
    blank line, and plain text extraction throws that away. The body margin
    moves between pages (recto and verso are mirrored), so the reference
    point is the most common left edge on the page, not the smallest.
    """
    # Four pages of this book hold landscape tables set at 90 degrees.
    # Extraction walks them along the wrong axis and produces reversed,
    # interleaved characters -- "02 otni eunitnoc 4202" -- which reads as
    # text to everything downstream, embeds happily, and surfaces as a
    # citation made of nonsense. Better to say the table is missing.
    chars = page.chars
    rotated = sum(1 for c in chars if not c.get("upright", True))
    if chars and rotated / len(chars) > 0.5:
        turned = upright_copy(pdf_path, index) if pdf_path is not None else None
        if turned is not None and not looks_scrambled(turned.extract_text() or ""):
            page = turned
        else:
            # Some of these pages hold two text runs interleaved, which no
            # amount of deduplication untangles. Say so rather than emit it.
            return [{"text": ROTATED_NOTE, "indent": True, "rotated": True}]
    elif rotated:
        page = page.filter(lambda o: o.get("upright", True))

    lines = page.extract_text_lines()
    if not lines:
        return []
    # A page has two common left edges: the body margin and the paragraph
    # indent, and on a page of short paragraphs they can tie exactly, so
    # "most common" picks the indent and every paragraph break is lost.
    # The body margin is the LEFTMOST edge that recurs; one-off edges
    # (a centred heading, a signature block) are excluded by the threshold.
    edges = [round(l["x0"]) for l in lines]
    floor = max(2, len(lines) * 0.10)
    common = [e for e in set(edges) if edges.count(e) >= floor]
    margin = min(common) if common else min(edges)
    out = []
    for l in lines:
        text = l["text"].strip()
        if not text:
            continue
        out.append({
            "text": text,
            "indent": (l["x0"] - margin) > INDENT_PT,
        })
    return out


def read_index(pdf, first, last):
    """The book's LETTERS BY NUMBER pages: {letter number: (title, printed page)}."""
    out = {}
    for i in range(first, last):
        for line in (pdf.pages[i].extract_text() or "").split("\n"):
            m = INDEX_ROW.match(line)
            if m:
                out[int(m.group(1))] = (m.group(2).strip(), int(m.group(3)))
    return out


def candidates(pages):
    """Every '(N) ...' line in the body, with its wrapped continuation."""
    out = {}
    for pno, lines in pages:
        for j, rec in enumerate(lines):
            line = rec["text"]
            m = NUMBERED.match(line)
            if not m:
                continue
            raw = m.group(2).strip()
            joined = raw
            nxt = lines[j + 1]["text"].strip() if j + 1 < len(lines) else ""
            if nxt and not ADDRESSEE.match(nxt):
                joined = f"{raw} {nxt}".strip()
            out.setdefault(int(m.group(1)), []).append(
                {"page": pno, "line": j, "raw": raw, "joined": joined})
    return out


def page_offset(index, cands):
    """Printed page number plus this offset gives the PDF page."""
    tally = {}
    for n, (_, printed) in index.items():
        for c in cands.get(n, []):
            tally[c["page"] - printed] = tally.get(c["page"] - printed, 0) + 1
    if not tally:
        sys.exit("Could not align the index with the body.")
    return max(tally.items(), key=lambda kv: kv[1])[0]


def place(index, cands, pages, offset):
    """Decide where each letter actually begins. Returns {(page, line): (n, title)}."""
    placed, missing = {}, []
    for n, (title, printed) in sorted(index.items()):
        want = printed + offset
        best, score = None, 0.0
        for c in cands.get(n, []):
            if abs(c["page"] - want) > PAGE_SLACK:
                continue
            s = max(difflib.SequenceMatcher(None, norm(title), norm(c["raw"])).ratio(),
                    difflib.SequenceMatcher(None, norm(title), norm(c["joined"])).ratio())
            if s > score:
                best, score = c, s

        # The supplements restart their page numbering, so a letter can sit
        # nowhere near where the index implies. Fall back to its title.
        if not best or score < TITLE_MATCH:
            for c in cands.get(n, []):
                s = max(difflib.SequenceMatcher(None, norm(title), norm(c["raw"])).ratio(),
                        difflib.SequenceMatcher(None, norm(title), norm(c["joined"])).ratio())
                if s > score:
                    best, score = c, s

        if best and score >= TITLE_MATCH:
            placed[(best["page"], best["line"])] = (n, title)
        else:
            missing.append((n, title, printed))
    return placed, missing


def to_markdown(pages, placed, book_title, offset=0):
    """offset: printed page + offset = PDF page, so PDF page - offset is the
    number printed in the book. Citations carry the printed one, because a
    member checking a letter is holding the book, not the PDF."""
    out, para = [f"# {book_title}", ""], []
    seen_first = False
    last_page = None
    pending_page = None

    def flush():
        if para:
            out.append(" ".join(para))
            out.append("")
            para.clear()

    for pno, lines in pages:
        if pno != last_page:
            # Hold the marker until a paragraph actually ends. Letters run
            # across page breaks constantly, and planting it the moment the
            # page turns splits a sentence in half -- which is the very thing
            # the rejoin pass below exists to undo. A paragraph is cited to
            # the page it STARTS on, as tables are.
            pending_page = pno - offset
            last_page = pno
        for j, rec in enumerate(lines):
            key = (pno, j)
            if key in placed:
                n, title = placed[key]
                flush()
                out += [f"## ({n}) {title}", ""]
                seen_first = True
                continue
            if not seen_first:
                continue
            text = rec["text"]
            if not text or PAGE_NOISE.match(text) or DATELINE.match(text):
                continue
            # An indent or a lettered sub-clause opens a new paragraph.
            if text == ROTATED_NOTE:
                flush()
                prev = next((x for x in reversed(out) if x != ""), None)
                if prev == ROTATED_NOTE:
                    continue
                out += [ROTATED_NOTE, ""]
                continue
            if rec["indent"] or SUBCLAUSE.match(text):
                flush()
            if not para and pending_page is not None:
                out += [f"<!-- page {pending_page} -->", ""]
                pending_page = None
            para.append(text)
    flush()

    # Hanging indents (definition lists, signature blocks) put continuation
    # lines further right than their first line, which reads as a paragraph
    # break and splits sentences in half. Rejoin anything whose predecessor
    # did not actually finish a sentence.
    blocks = [x for x in out if x != ""]
    merged = []
    for block in blocks:
        if (merged and not block.startswith("#") and not merged[-1].startswith("#")
                and not block.startswith("<!--") and not merged[-1].startswith("<!--")
                and not ENDS_SENTENCE.search(merged[-1])
                and not NEW_THOUGHT.match(block)):
            merged[-1] = f"{merged[-1]} {block}"
            continue
        merged.append(block)
    return "\n\n".join(merged) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("-o", "--out", type=Path, default=Path("lma.md"))
    ap.add_argument("--index-pages", default="10-16",
                    help="PDF pages holding LETTERS BY NUMBER (default 10-16)")
    ap.add_argument("--body-start", type=int, default=17,
                    help="first PDF page of the letters (default 17)")
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()

    if not args.pdf.exists():
        sys.exit(f"No such file: {args.pdf}")

    first, last = (int(x) for x in args.index_pages.split("-"))

    with pdfplumber.open(args.pdf) as pdf:
        index = read_index(pdf, first - 1, last - 1)
        pages = [(i + 1, read_page_lines(pdf.pages[i], args.pdf, i))
                 for i in range(args.body_start - 1, len(pdf.pages))]

    if not index:
        sys.exit("No letters found in the index pages — check --index-pages.")

    cands = candidates(pages)
    offset = page_offset(index, cands)
    placed, missing = place(index, cands, pages, offset)

    total_lines = sum(len(c) for c in cands.values())
    md = to_markdown(pages, placed, "Letters, Memoranda and Agreements", offset)
    args.out.write_text(md, encoding="utf-8")

    print(f"{len(index)} letters in the index")
    print(f"{len(placed)} placed, {len(missing)} not found")
    print(f"{total_lines - len(placed)} '(n)' lines rejected as cross-references")
    print(f"page offset: printed + {offset}")
    print(f"wrote {args.out} ({len(md):,} chars)")

    if args.report and missing:
        print("\nNot placed:")
        for n, title, printed in missing:
            print(f"  ({n}) {title}  [index page {printed}]")


if __name__ == "__main__":
    main()
