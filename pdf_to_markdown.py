#!/usr/bin/env python3
"""
Convert a union contract PDF into structured Markdown.

    pip install pdfplumber
    python pdf_to_markdown.py contract.pdf -o contract.md

The heading patterns below are the only part you should need to tune.
Run with --report to see lines that look like headings but didn't match,
then add patterns until the report is empty.
"""

import argparse
import re
import sys
from pathlib import Path

try:
    import pdfplumber
except ImportError:
    sys.exit("pdfplumber is not installed.  pip install pdfplumber")


# --------------------------------------------------------------------------
# Heading patterns, checked in order.  (level, compiled regex)
# Tune these to your contract.
# --------------------------------------------------------------------------
# Tuned for the UAW-FCA Production, Maintenance and Parts agreement, which
# nests ALL-CAPS topic headings over "(12) Numbered Section Title" headings.
PATTERNS = [
    # (12) Section Title  -- the numbered sections, checked before the
    # all-caps rule so a short all-caps section title still gets level 2.
    # Titles may contain abbreviation dots ("S.U.B.P."), so allow a period
    # unless it is followed by a space and a lowercase word -- that is a
    # sentence continuing, not a title.
    (2, re.compile(r"^\s*\*?\((\d{1,3})\)\s+([A-Z](?!.*\.\s+[a-z]).{2,70})$")),
    # ALL-CAPS topic heading: RECOGNITION, DISCHARGE AND DISCIPLINE, ...
    (1, re.compile(r"^\s*([A-Z][A-Z0-9 ’'&/,.()–-]{3,60})$")),
    # Generic fallbacks, harmless here, useful on other contracts.
    (1, re.compile(r"^\s*(ARTICLE\s+(?:[IVXLCDM]+|\d+)[^.]{0,60})$", re.I)),
    (1, re.compile(r"^\s*(APPENDIX\s+[A-Z0-9]+[^.,]{0,50})$")),
    (2, re.compile(r"^\s*(SECTION\s+[\d.]+\b.*)$", re.I)),
]

# Subsection markers like "(a)--" start a new paragraph but are not headings.
SUBSECTION = re.compile(r"^\(([a-z]{1,2}|[ivx]{1,4})\)\s*--")

# An ALL-CAPS line that ends this way is a wrapped sentence (the check-off
# authorization form is set in caps), not a topic heading.
NOT_A_HEADING = re.compile(
    r"(\b(OF|OR|AND|THE|TO|IN|A|AN|AS|FOR|BY|WITH|FROM|THAT|SHALL|IS|ON|AT)$)|[.,;:]$"
)

# Lines that look structural but are page furniture, not headings.
NOISE = [
    re.compile(r"^\s*(page\s+)?\d{1,4}\s*$", re.I),
    re.compile(r"^\s*-\s*\d{1,4}\s*-\s*$"),
    re.compile(r"^\s*$"),
    re.compile(r"\.{4,}\s*\*?\d*\s*\d+\s*$"),   # table-of-contents dot leaders
    re.compile(r"^\s*LITHO IN U\.S\.A\.\s*$", re.I),
]

# Short ALL-CAPS lines are heading candidates worth reporting on.
CANDIDATE = re.compile(r"^[A-Z][A-Z0-9 ,.'&/()\u2013\u2014-]{3,70}$")


def is_noise(line: str) -> bool:
    return any(p.match(line) for p in NOISE)


def classify(line: str):
    """Return (level, text) if the line is a heading, else None."""
    for level, pattern in PATTERNS:
        m = pattern.match(line)
        if m:
            if level == 1 and NOT_A_HEADING.search(line.strip()):
                return None
            text = " ".join(g for g in m.groups() if g)
            if m.re.groups == 2:           # "(12) Title" -> "(12) Title"
                text = f"({m.group(1)}) {m.group(2).strip()}"
            return level, " ".join(text.split())
    return None


def dehyphenate(lines):
    """Join words split across line breaks: 'employ-\\nment' -> 'employment'."""
    out = []
    for line in lines:
        if out and out[-1].endswith("-") and line[:1].islower():
            out[-1] = out[-1][:-1] + line.lstrip()
        else:
            out.append(line)
    return out


def cell(value):
    """One table cell as a single Markdown-safe line."""
    if not value:
        return ""
    return ", ".join(part.strip() for part in value.split("\n") if part.strip()
                     ).replace("|", "\\|")


def find_tables(page):
    """
    Return ([(markdown, top)], [bbox]) for the tables on this page.
    Tables with fewer than two rows or columns are ignored -- those are
    usually just a boxed paragraph, which reads better as prose.
    """
    out, zones = [], []
    try:
        found = page.find_tables()
    except Exception:
        return out, zones

    for t in found:
        try:
            rows = [[cell(c) for c in row] for row in t.extract()]
        except Exception:
            continue
        rows = [r for r in rows if any(r)]
        if len(rows) < 2 or len(rows[0]) < 2:
            continue

        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        header, body = rows[0], rows[1:]
        md = ["| " + " | ".join(header) + " |",
              "| " + " | ".join(["---"] * width) + " |"]
        md += ["| " + " | ".join(r) + " |" for r in body]

        out.append(("\n".join(md), t.bbox[1]))
        zones.append(t.bbox)
    return out, zones


def in_zone(line, zones):
    """True if a text line sits inside one of the table bounding boxes."""
    mid = (line["top"] + line["bottom"]) / 2
    return any(y0 <= mid <= y1 and line["x0"] >= x0 - 2 and line["x1"] <= x1 + 2
               for x0, y0, x1, y1 in zones)


def extract(pdf_path: Path, report: bool, first_page: int = 1,
            last_page: int = 0):
    blocks = []          # list of (kind, payload) where kind in {"h", "p", "page"}
    candidates = []      # unmatched heading-ish lines, for --report
    empty_pages = []

    with pdfplumber.open(pdf_path) as pdf:
        total = len(pdf.pages)
        for i, page in enumerate(pdf.pages, start=1):
            if i < first_page or (last_page and i > last_page):
                continue
            text = page.extract_text() or ""
            if len(text.strip()) < 40:
                empty_pages.append(i)
                continue

            blocks.append(("page", i))

            # Line positions tell us where paragraphs start: this contract
            # indents the first line of each paragraph instead of using
            # blank lines, and plain text extraction throws that away.
            # Tables are pulled out whole and rendered as Markdown. Read
            # line by line instead, a table collapses into a jumble -- the
            # eligibility charts in this contract put the day count in one
            # column and the relationships in another, and flattening them
            # silently attaches the wrong number to the wrong relative.
            tables, table_zones = find_tables(page)

            try:
                raw_lines = page.extract_text_lines()
                margin = min((ln["x0"] for ln in raw_lines), default=0)
                keep = [ln for ln in raw_lines if not in_zone(ln, table_zones)]
                indents = [ln["x0"] - margin > 4 for ln in keep]
                texts = [ln["text"].rstrip() for ln in keep]
                table_after = {}   # index in `texts` -> tables to emit after it
                for md, top in tables:
                    idx = sum(1 for ln in keep if ln["top"] < top)
                    table_after.setdefault(idx, []).append(md)
            except Exception:
                texts = [ln.rstrip() for ln in text.splitlines()]
                indents = [False] * len(texts)
                table_after = {}

            texts = dehyphenate(texts)
            indents = indents[: len(texts)] + [False] * (len(texts) - len(indents))

            buffer = []
            for position, (line, indented) in enumerate(zip(texts, indents)):
                for md in table_after.pop(position, []):
                    if buffer:
                        blocks.append(("p", " ".join(buffer)))
                        buffer = []
                    blocks.append(("table", md))
                if is_noise(line):
                    continue
                hit = classify(line)
                stripped = line.strip()
                if hit:
                    if buffer:
                        blocks.append(("p", " ".join(buffer)))
                        buffer = []
                    # A topic heading wrapped over two lines is one heading.
                    if (blocks and blocks[-1][0] == "h"
                            and blocks[-1][1][0] == 1 and hit[0] == 1):
                        prev = blocks.pop()[1]
                        hit = (1, f"{prev[1]} {hit[1]}")
                    blocks.append(("h", hit))
                else:
                    # A new paragraph starts on an indent or a "(a)--" marker.
                    if buffer and (indented or SUBSECTION.match(stripped)):
                        blocks.append(("p", " ".join(buffer)))
                        buffer = []
                    if report and CANDIDATE.match(stripped):
                        candidates.append((i, stripped))
                    buffer.append(stripped)
            if buffer:
                blocks.append(("p", " ".join(buffer)))

            print(f"  page {i}/{total}", end="\r", file=sys.stderr)

    print(file=sys.stderr)
    return blocks, candidates, empty_pages


def render(blocks, title: str) -> str:
    out = [f"# {title}", ""]
    for kind, payload in blocks:
        if kind == "page":
            out.append(f"<!-- page {payload} -->")
            out.append("")
        elif kind == "h":
            level, text = payload
            out.append("#" * (level + 1) + " " + text)
            out.append("")
        elif kind == "table":
            out.append(payload)
            out.append("")
        else:
            out.append(payload)
            out.append("")
    # collapse runs of blank lines
    text = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("-o", "--out", type=Path, default=None)
    ap.add_argument("-t", "--title", default=None,
                    help="H1 for the document (default: the filename)")
    ap.add_argument("--first-page", type=int, default=1,
                    help="skip front matter / table of contents before this page")
    ap.add_argument("--last-page", type=int, default=0,
                    help="stop before back matter (0 = read to the end)")
    ap.add_argument("--report", action="store_true",
                    help="list ALL-CAPS lines that did not match a heading pattern")
    args = ap.parse_args()

    if not args.pdf.exists():
        sys.exit(f"No such file: {args.pdf}")

    out_path = args.out or args.pdf.with_suffix(".md")
    title = args.title or args.pdf.stem.replace("_", " ").replace("-", " ").title()

    print(f"Reading {args.pdf}", file=sys.stderr)
    blocks, candidates, empty_pages = extract(args.pdf, args.report, args.first_page, args.last_page)

    headings = sum(1 for k, _ in blocks if k == "h")
    if headings == 0:
        print("\nWARNING: no headings matched. The output will be one flat blob,",
              file=sys.stderr)
        print("which makes for poor retrieval. Tune PATTERNS before embedding.",
              file=sys.stderr)

    out_path.write_text(render(blocks, title), encoding="utf-8")

    print(f"\nWrote {out_path}", file=sys.stderr)
    print(f"  {headings} headings across {len(blocks)} blocks", file=sys.stderr)

    if empty_pages:
        print(f"\n  {len(empty_pages)} page(s) had no extractable text: "
              f"{empty_pages[:12]}{' ...' if len(empty_pages) > 12 else ''}",
              file=sys.stderr)
        print("  That means a scanned PDF. OCR it first:", file=sys.stderr)
        print("    ocrmypdf --skip-text contract.pdf contract-ocr.pdf", file=sys.stderr)

    if args.report and candidates:
        print(f"\n  {len(candidates)} unmatched heading candidates:", file=sys.stderr)
        seen = set()
        for page, line in candidates:
            if line not in seen:
                seen.add(line)
                print(f"    p{page}: {line}", file=sys.stderr)


if __name__ == "__main__":
    main()
