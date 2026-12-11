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
import collections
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
# "(12) Section Title" sits a level BELOW "Section 9. Schedule of Benefits".
# The National Agreement numbers its sections (12) directly under an all-caps
# topic, and has no "Section 9." headings, so the skipped level there pads
# with an empty string that the breadcrumb filters out and its citations do
# not change. Exhibit B, the Pension Agreement and the Savings Plan nest both:
# Article II > Section 9. Schedule of Benefits > (1) Life and Accidental Death
# and Dismemberment. At the same level the schedule became a SIBLING of the
# section it belongs to, leaving "Section 9." holding its first line -- 19
# characters -- and its 5,258-character table cited to a heading that never
# says which section it came from.
NUMBERED_LEVEL = 3

PATTERNS = [
    # (12) Section Title  -- the numbered sections, checked before the
    # all-caps rule so a short all-caps section title still gets a level.
    # Titles may contain abbreviation dots ("S.U.B.P."), so allow a period
    # unless it is followed by a space and a lowercase word -- that is a
    # sentence continuing, not a title.
    (NUMBERED_LEVEL,
     re.compile(r"^\s*\*?\((\d{1,3})\)\s+([A-Z](?!.*\.\s+[a-z]).{2,70})$")),
    # ALL-CAPS topic heading: RECOGNITION, DISCHARGE AND DISCIPLINE, ...
    (1, re.compile(r"^\s*([A-Z][A-Z0-9 ’'&/,.()–-]{3,60})$")),
    # Generic fallbacks, harmless here, useful on other contracts.
    # "Article II. GROUP LIFE AND DISABILITY" -- the period after the numeral
    # used to disqualify it, so the heading stayed body text and the word that
    # wrapped onto the next line, "INSURANCE", became the heading instead: 314
    # of Exhibit B's chunks were cited to it. Case-sensitive, and the title
    # must be set in caps, or ordinary sentences opening "Article II. The
    # Company shall..." are promoted too.
    (1, re.compile(r"^\s*((?:ARTICLE|Article)\s+(?:[IVXLCDM]+|\d+)[.:]?\s*$"
                   r"|(?:ARTICLE|Article)\s+(?:[IVXLCDM]+|\d+)[.:]?\s*"
                   r"[A-Z][A-Z0-9 ,'&/()\u2013-]{2,60})$")),
    (1, re.compile(r"^\s*(APPENDIX\s+[A-Z0-9]+[^.,]{0,50})$")),
    # "Section 8. Hearing Aid Expense Benefits" is a heading. A benefits book
    # is also full of wrapped lines that merely BEGIN with a statutory
    # reference -- "section 401(a)(17)(B) (the "401(a)(17) Limit"). For" --
    # and the old case-insensitive ".*" swallowed those, cutting paragraphs in
    # half mid-sentence and filing the remainder under a nonsense citation. So:
    # case matters, and the number must be followed by a capitalised title or
    # by nothing at all.
    (2, re.compile(r"^\s*((?:SECTION|Section)\s+[\d.]+\s*$"
                   r"|(?:SECTION|Section)\s+[\d.]+[.:–-]?\s+[A-Z][^\n]{0,70})$")),
]

# Subsection markers like "(a)--" start a new paragraph but are not headings.
SUBSECTION = re.compile(r"^\(([a-z]{1,2}|[ivx]{1,4})\)\s*--")

# An ALL-CAPS line ending on a dangling function word is a wrapped sentence
# (the check-off authorization form is set in caps), not a topic heading.
STOPWORDS = r"OF|OR|AND|THE|TO|IN|A|AN|AS|FOR|BY|WITH|FROM|THAT|SHALL|IS|ON|AT"
DANGLING_END = re.compile(rf"\b({STOPWORDS})$")
TRAILING_PUNCT = re.compile(r"[.,;:]$")

# A line that OPENS on one of those words is the tail of a heading that wrapped
# ("AUTHORIZATION / FOR CHECK-OFF OF DUES"). Promoting the tail files whatever
# follows under half a title -- 37 pension sections landed under "FOR CHECK-OFF
# OF DUES", which tells a member nothing about where their pension rights live.
DANGLING_START = re.compile(rf"^\s*({STOPWORDS})\b")

# A paragraph that runs over a page break has to be put back together, or a
# chunk starts mid-sentence and the number that answers the question is
# stranded on the page before: "...shall be paid for three (3)" | "full
# working days in the case of the death of a spouse". A page ends mid
# sentence when its last line has no terminal punctuation, and the next page
# continues it when its first line opens lower case.
SENTENCE_END = re.compile(r"""[.;:!?]["')\]]?$""")
CONTINUATION = re.compile(r"^[a-z]")

# Signature blocks. These books are mostly signed letters, and every one ends
# in the parties' names set in caps. Promoted, they became the citation for
# everything that followed: 293 chunks were filed under "INTERNATIONAL UNION,
# UAW". The words stay in the body; they just stop being a heading.
SIGNATURE = re.compile(
    r"^\s*(INTERNATIONAL UNION|UNITED AUTOMOBILE|AGRICULTURAL IMPLEMENT"
    r"|FCA US LLC|(DAIMLER)?CHRYSLER (CORPORATION|LLC|GROUP)|DAIMLERCHRYSLER"
    r"|FIAT CHRYSLER|STELLANTIS"
    r"|ACCEPTED AND APPROVED|APPROVED)\b", re.I)

# A dangling LAST word is the only thing these override: "APPENDIX A" is a real
# heading left looking like a sentence stranded on the article "a". A trailing
# semicolon still disqualifies, or cross-references such as "Article II,
# Section 6E;" become headings and swallow the sections beneath them.
STRUCTURAL = re.compile(r"^\s*(ARTICLE|APPENDIX|EXHIBIT|SECTION|SCHEDULE)\b", re.I)

# "(81) Bereavement Pay" is a section. "(1) The following Covered Dental
# Expenses shall" is the first line of a paragraph that happens to be
# numbered, and promoting it displaced "Section 6. Dental Expense Benefits"
# as the citation for every chunk of dental coverage -- so a member asking
# about dental was answered correctly from the right pages and told it came
# from the group life insurance article.
#
# A section title is capitalised; a wrapped sentence is not. Small joining
# words stay lowercase in a title, so only words of four letters or more
# have to carry a capital.
SMALL_WORDS = {"of", "or", "and", "the", "to", "in", "a", "an", "as", "for",
               "by", "with", "from", "that", "is", "on", "at", "per", "up",
               # Longer prepositions and conjunctions stay lowercase in a
               # title too. Leaving them out cost a whole section: the
               # book prints "(66) Transfer of Employees within the
               # Plant", "within" failed the capital test, and the
               # heading became body text -- so Section 66 was absent
               # from the index entirely while 65 and 67 were fine. A
               # member asking about moving departments inside their own
               # plant was answered from (67) Transfer of Employees
               # Between Plants: the wrong rule, correctly cited.
               "within", "under", "between", "through", "throughout",
               "into", "onto", "upon", "over", "about", "after",
               "before", "during", "against", "without", "than",
               "until", "while", "when", "where", "nor", "but", "yet"}


def title_case(text):
    words = re.findall(r"[A-Za-z][A-Za-z'\u2019-]*", text)
    if not words:
        return False
    return not any(len(w) >= 4 and w.lower() not in SMALL_WORDS
                   and not w[0].isupper() for w in words[1:])

# Lines that look structural but are page furniture, not headings.
NOISE = [
    re.compile(r"^\s*(page\s+)?\d{1,4}\s*$", re.I),
    re.compile(r"^\s*-\s*\d{1,4}\s*-\s*$"),
    re.compile(r"^\s*$"),
    re.compile(r"\.{4,}\s*\*?\d*\s*\d+\s*$"),   # table-of-contents dot leaders
    re.compile(r"^\s*LITHO IN U\.S\.A\.\s*$", re.I),
]

# Some books are typeset in a subsetted font carrying no ToUnicode map, so
# every glyph extracts as "(cid:N)" instead of a letter. The whole of the
# UAW-FCA Exhibits C-F book is like this: 115,188 of them across all 146
# pages, which would have embedded as pure noise and answered SUB pay and
# profit-sharing questions with gibberish.
#
# The codes are the character set shifted by a fixed amount, so the offset is
# recovered rather than assumed: the commonest glyph in any prose document is
# the space, so whatever cid appears most often IS the space, and the distance
# from 32 gives the offset for every other character.
CID = re.compile(r"\(cid:(\d+)\)")

# Ligatures and smart quotes sit outside the shifted range and are read off
# their surroundings ("bene[]t", "Employee[]s"). Verified in context, not guessed.
CID_SPECIAL = {
    191: "fi", 192: "fl", 4231: "ff", 4232: "ffi",
    179: "\u201c", 180: "\u201d", 182: "\u2019",
    177: " ",          # a column separator in the two-column letters
}


# A footer is often the bare number, but the Local 1700 book prints
# "4 Sterling Heights Assembly Plant", so take a number at either end of the
# line. That lets body text ("2. The employee has not been absent...") in as a
# candidate too; those scatter while the real offset repeats, and the modal
# vote below keeps only a clear majority.
PRINTED_NUM = re.compile(r"^\s*(\d{1,4})\b|\b(\d{1,4})\s*$")

# Some books set their article headings bare -- the body page says only
# "ARTICLE VI", while the table of contents says "Article VI - Loans to
# Participants". Cited bare, it sends a member to hunt through a 117-page
# book; embedded bare, the heading contributes nothing to the search, which
# is why "can I take a loan against my savings plan" never reached Article
# VI. The titles are in the book, so take them from the book.
TOC_ARTICLE = re.compile(
    r"\bArticle\s+([IVXL]+|\d{1,2})\s*[\u2013\u2014-]\s*([A-Za-z][^.\n]{2,60}?)\s*(?:\.{2,}|\s\d{1,4}\s*$|$)",
    re.M)
BARE_ARTICLE = re.compile(r"^\s*(?:ARTICLE|Article)\s+([IVXL]+|\d{1,2})\s*$")


def toc_article_titles(pdf, first_page):
    """{'VI': 'Loans to Participants'} read off the front matter.

    A number is used only where the book gives it ONE title. The Exhibits
    book holds four separate exhibits, each numbering its articles from one,
    so "Article III" is Duration of Benefits in Exhibit D and Enrollment in
    Exhibit F -- and a confidently wrong title on a citation is worse than
    no title at all. Where the book is ambiguous, leave the heading alone.
    """
    front = "\n".join((pdf.pages[i].extract_text() or "")
                       for i in range(0, min(first_page - 1, 12)))
    seen = collections.defaultdict(set)
    for m in TOC_ARTICLE.finditer(front):
        seen[m.group(1).upper()].add(" ".join(m.group(2).split()))
    dropped = sorted(k for k, v in seen.items() if len(v) != 1)
    if dropped:
        print(f"  article numbers the contents page gives more than one "
              f"title to, left bare: {', '.join(dropped)}", file=sys.stderr)
    return {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}


def printed_page_offset(pdf, first_page, last_page):
    """How far the PDF index runs ahead of the number printed on the page.

    Front matter is numbered in roman or not at all, so PDF page 119 of the
    Exhibits book is printed "113". Citing the index sends a member six pages
    wrong in the book they are holding, which defeats the point of citing at
    all. Read the printed number off each page and take the modal difference.
    """
    diffs = []
    hi = last_page or len(pdf.pages)
    for i in range(first_page, min(hi, first_page + 120) + 1):
        lines = (pdf.pages[i - 1].extract_text() or "").strip().splitlines()
        for line in reversed(lines[-3:]):
            m = PRINTED_NUM.search(line)
            if m:
                diffs.append(i - int(m.group(1) or m.group(2)))
                break
    if len(diffs) < 10:
        return 0
    offset, hits = collections.Counter(diffs).most_common(1)[0]
    # Only trust a clear majority; a stray figure in a table can look like a
    # page number, and a wrong offset is worse than none.
    return offset if hits >= 0.6 * len(diffs) else 0


def cid_offset(pages_text):
    """Derive the shift from the most frequent code, which must be the space."""
    counts = collections.Counter(
        int(n) for t in pages_text for n in CID.findall(t))
    if not counts:
        return None
    commonest, _ = counts.most_common(1)[0]
    return 32 - commonest


def decode_cid(text, offset):
    def one(m):
        v = int(m.group(1))
        if v in CID_SPECIAL:
            return CID_SPECIAL[v]
        ch = v + offset
        return chr(ch) if 32 <= ch <= 126 else ""
    return CID.sub(one, text)


# Short ALL-CAPS lines are heading candidates worth reporting on.
CANDIDATE = re.compile(r"^[A-Z][A-Z0-9 ,.'&/()\u2013\u2014-]{3,70}$")


def is_noise(line: str) -> bool:
    return any(p.match(line) for p in NOISE)


def classify(line: str):
    """Return (level, text) if the line is a heading, else None."""
    for level, pattern in PATTERNS:
        m = pattern.match(line)
        if m:
            # A numbered line that is not title case is a paragraph that
            # happens to be numbered. Fall through: a later pattern may
            # still claim it, and if none does it stays body text.
            if level == NUMBERED_LEVEL and m.group(0).lstrip().startswith("(") \
                    and not title_case(m.group(2)):
                continue
            if level == 1:
                stripped = line.strip()
                if SIGNATURE.match(stripped) or DANGLING_START.match(stripped):
                    return None
                if TRAILING_PUNCT.search(stripped):
                    return None
                if DANGLING_END.search(stripped) and not STRUCTURAL.match(stripped):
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


def find_ruled_tables(page):
    """
    Tables drawn with visible lines. Returns ([(markdown, top)], [bbox]).
    Stray rules in the page art produce phantom tables of mostly-empty
    cells, so a table has to be substantially full to count.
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

        filled = sum(1 for r in rows for c in r if c.strip())
        if filled / (len(rows) * width) < 0.6:
            continue
        if sum(len(c) for r in rows for c in r) < 20:
            continue

        header, body = rows[0], rows[1:]
        md = ["| " + " | ".join(header) + " |",
              "| " + " | ".join(["---"] * width) + " |"]
        md += ["| " + " | ".join(r) + " |" for r in body]

        out.append(("\n".join(md), t.bbox[1]))
        zones.append(t.bbox)
    return out, zones


def find_tables(page):
    """Ruled tables first, then borderless ones in the space they leave."""
    out, zones = find_ruled_tables(page)
    for md, top, bbox in find_text_tables(page, zones):
        out.append((md, top))
        zones.append(bbox)
    out.sort(key=lambda x: x[1])
    return out, zones


# --- Borderless tables -------------------------------------------------
# Many charts in this contract are laid out with whitespace and no ruling
# lines, so pdfplumber's line-based detection cannot see them. The vacation
# entitlement chart is one, and flattening it put the hours in the wrong
# rows. These rebuild a table from where the words actually sit.

GAP = 10.0          # horizontal gap between words that separates columns
MIN_DATA_ROWS = 3
MAX_COLS = 6
CONT_WORDS = 4      # a wrapped cell is short; prose is not


def _clusters(words, gap=GAP):
    out, cur = [], [words[0]]
    for w in words[1:]:
        if w["x0"] - cur[-1]["x1"] > gap:
            out.append(cur); cur = [w]
        else:
            cur.append(w)
    out.append(cur)
    return [{"text": " ".join(x["text"] for x in c), "x0": c[0]["x0"]} for c in out]


def _lines(page, exclude=()):
    def inside(w):
        mid = (w["top"] + w["bottom"]) / 2
        return any(y0 <= mid <= y1 for _, y0, _, y1 in exclude)
    buckets = {}
    for w in page.extract_words():
        if inside(w):
            continue
        buckets.setdefault(round(w["top"] / 3), []).append(w)
    out = []
    for k in sorted(buckets):
        ws = sorted(buckets[k], key=lambda w: w["x0"])
        out.append({"top": min(w["top"] for w in ws),
                    "bottom": max(w["bottom"] for w in ws),
                    "cells": _clusters(ws)})
    return out


def _columns(rows):
    xs = sorted(c["x0"] for r in rows for c in r["cells"])
    cols, cur = [], [xs[0]]
    for x in xs[1:]:
        if x - cur[-1] > 25:
            cols.append(sum(cur) / len(cur)); cur = [x]
        else:
            cur.append(x)
    cols.append(sum(cur) / len(cur))
    return cols


def _aligned(line, cols, tol=25):
    return all(min(abs(c["x0"] - x) for x in cols) <= tol for c in line["cells"])


def _assign(cells, cols):
    row = [""] * len(cols)
    for c in cells:
        i = min(range(len(cols)), key=lambda j: abs(cols[j] - c["x0"]))
        row[i] = (row[i] + " " + c["text"]).strip()
    return row


def find_text_tables(page, exclude=()):
    lines = _lines(page, exclude)
    multi = [i for i, l in enumerate(lines) if len(l["cells"]) >= 2]
    found, used = [], set()

    for start in multi:
        if start in used:
            continue
        # Grow down over multi-cluster lines and short wrapped continuations.
        body_idx, i = [], start
        while i < len(lines):
            n = len(lines[i]["cells"])
            if n >= 2:
                body_idx.append(i); i += 1
            elif body_idx and n == 1 and len(lines[i]["cells"][0]["text"].split()) <= CONT_WORDS:
                body_idx.append(i); i += 1
            else:
                break
        rows = [lines[k] for k in body_idx if len(lines[k]["cells"]) >= 2]
        if len(rows) < MIN_DATA_ROWS:
            continue

        cols = _columns(rows)
        if not (2 <= len(cols) <= MAX_COLS):
            continue

        # A one-cluster line only continues the table if it sits in column 0.
        while body_idx and len(lines[body_idx[-1]]["cells"]) == 1:
            if lines[body_idx[-1]]["cells"][0]["x0"] < cols[1] - 20:
                break
            body_idx.pop()

        # Grow up over stacked header lines: aligned, digit-free, short.
        head_idx = []
        k = start - 1
        while k >= 0:
            l = lines[k]
            txt = " ".join(c["text"] for c in l["cells"])
            single_in_col0 = (len(l["cells"]) == 1
                              and abs(l["cells"][0]["x0"] - cols[0])
                              < abs(l["cells"][0]["x0"] - cols[1]))
            if (l["cells"] and _aligned(l, cols) and not re.search(r"\d", txt)
                    and len(txt.split()) <= 8 and k not in used
                    and not single_in_col0):
                head_idx.insert(0, k); k -= 1
            else:
                break

        block = head_idx + body_idx
        md = _render([lines[k] for k in block], cols)
        if not md:
            continue
        top = lines[block[0]]["top"]
        if any(y0 <= top <= y1 for _, y0, _, y1 in exclude):
            continue
        used.update(block)
        found.append((md, top,
                      (0, top - 2, page.width, lines[block[-1]]["bottom"] + 2)))
    return found


def _render(block, cols):
    grid = []
    for ln in block:
        row = _assign(ln["cells"], cols)
        if len(ln["cells"]) == 1 and grid and row[0]:
            grid[-1][0] = (grid[-1][0] + " " + row[0]).strip()
        else:
            grid.append(row)

    first = next((k for k, r in enumerate(grid)
                  if any(re.search(r"\d", c) for c in r[1:])), None)
    if first is None or first == 0:
        # No header line above and no digit boundary: the table has no header
        # row. An empty one keeps every data row instead of eating the first.
        header, body = [""] * len(cols), grid
    else:
        header = [" ".join(p for p in parts if p).strip() for parts in zip(*grid[:first])]
        body = grid[first:]

    body = [r for r in body if any(c.strip() for c in r)]
    if len(body) < MIN_DATA_ROWS:
        return None
    cells = [c for r in body for c in r if c]
    if not cells or sum(len(c) < 40 for c in cells) / len(cells) < 0.8:
        return None

    esc = lambda s: s.replace("|", "\\|")
    out = ["| " + " | ".join(esc(h) for h in header) + " |",
           "| " + " | ".join(["---"] * len(cols)) + " |"]
    out += ["| " + " | ".join(esc(c) for c in r) + " |" for r in body]
    return "\n".join(out)


def in_zone(line, zones):
    """True if a text line sits inside one of the table bounding boxes."""
    mid = (line["top"] + line["bottom"]) / 2
    return any(y0 <= mid <= y1 and line["x0"] >= x0 - 2 and line["x1"] <= x1 + 2
               for x0, y0, x1, y1 in zones)


# A draft watermark is set enormously larger than body text. The Local 1700
# book stamps "PROOF" in 65-71pt red over 9pt body copy, and because text
# extraction orders characters by position those five letters land INSIDE
# words: "communicaFtion", "SterliFng Heights", "sucOh as breakdowns".
# Nothing downstream can repair that, so they are dropped at the source.
WATERMARK_PT = 40.0


def drop_watermark(page):
    """A page with its oversize characters removed."""
    return page.filter(lambda obj: obj.get("size", 0) < WATERMARK_PT)


def extract(pdf_path: Path, report: bool, first_page: int = 1,
            last_page: int = 0, strip_watermark: bool = False,
            drop_lines=None, args_page_offset=None):
    blocks = []          # list of (kind, payload) where kind in {"h", "p", "page"}
    candidates = []      # unmatched heading-ish lines, for --report
    empty_pages = []

    with pdfplumber.open(pdf_path) as pdf:
        total = len(pdf.pages)

        # One pass to see whether this book is cid-encoded, and if so by how
        # much. Cheaper than being wrong about it on every page.
        sample = []
        for i, page in enumerate(pdf.pages, start=1):
            if i < first_page or (last_page and i > last_page):
                continue
            sample.append(page.extract_text() or "")
        page_offset = (args_page_offset if args_page_offset is not None
                       else printed_page_offset(pdf, first_page, last_page))
        if page_offset:
            print(f"  page numbers: PDF index runs {page_offset} ahead of the "
                  f"printed number; citing the printed one", file=sys.stderr)

        article_titles = toc_article_titles(pdf, first_page)
        if article_titles:
            print(f"  article titles from the table of contents: "
                  f"{len(article_titles)}", file=sys.stderr)

        offset = cid_offset(sample)
        if offset is not None:
            n = sum(len(CID.findall(t)) for t in sample)
            print(f"  cid-encoded font: {n} glyphs, decoding with offset "
                  f"{offset:+d}", file=sys.stderr)

        # The paragraph buffer outlives the page loop so that a sentence
        # running over a page break stays one paragraph, and the page marker
        # waits for the first block that really belongs to the new page: a
        # carried paragraph has to be filed under the page it started on, or
        # a member sent to look it up lands a page late.
        buffer = []
        buffer_page = None   # the page the open paragraph started on
        page_no = None       # the page being read right now
        last_marker = None   # the page number last written into blocks

        def emit(block, page):
            """Append a block, writing its page marker first if it is new."""
            nonlocal last_marker
            if page is not None and page != last_marker:
                blocks.append(("page", page))
                last_marker = page
            blocks.append(block)

        for i, page in enumerate(pdf.pages, start=1):
            if strip_watermark:
                page = drop_watermark(page)
            if i < first_page or (last_page and i > last_page):
                continue
            text = page.extract_text() or ""
            if offset is not None:
                text = decode_cid(text, offset)
            if len(text.strip()) < 40:
                empty_pages.append(i)
                continue

            page_no = i - page_offset

            # Line positions tell us where paragraphs start: this contract
            # indents the first line of each paragraph instead of using
            # blank lines, and plain text extraction throws that away.
            # Tables are pulled out whole and rendered as Markdown. Read
            # line by line instead, a table collapses into a jumble -- the
            # eligibility charts in this contract put the day count in one
            # column and the relationships in another, and flattening them
            # silently attaches the wrong number to the wrong relative.
            tables, table_zones = find_tables(page)
            if offset is not None:
                # Tables and line boxes come straight off the page object, so
                # they never passed through the page-level decode above.
                tables = [(decode_cid(md, offset), top) for md, top in tables]

            try:
                raw_lines = page.extract_text_lines()
                if offset is not None:
                    for ln in raw_lines:
                        ln["text"] = decode_cid(ln["text"], offset)
                if drop_lines is not None:
                    # A running header or footer repeats on every page and,
                    # once lines are joined into paragraphs, ends up sitting
                    # inside the prose: "...by September 2, 2024. Sterling
                    # Heights Assembly Plant 59". Drop it before that happens.
                    raw_lines = [ln for ln in raw_lines
                                 if not drop_lines.search(ln["text"].strip())]
                keep = [ln for ln in raw_lines if not in_zone(ln, table_zones)]
                # The body's left edge is the position most lines share, not
                # the leftmost thing on the page. A bullet or a hanging "(3)"
                # sits further left than the prose, so taking the minimum made
                # every ordinary line measure as indented -- which turned each
                # line into its own paragraph and let a chunk boundary fall
                # anywhere, including the middle of a sentence.
                margin = collections.Counter(round(ln["x0"]) for ln in keep).most_common(1)
                margin = margin[0][0] if margin else 0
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

            # Decide what becomes of a paragraph left open by the previous
            # page. It carries on only if that page stopped mid sentence and
            # this one opens lower case with ordinary body text; anything
            # else -- a heading, a new indent, a number -- means the sentence
            # really did end at the page break, so close it where it started.
            if buffer:
                head = next((s for s in (ln.strip() for ln in texts)
                             if s and not is_noise(s)), "")
                if not (not SENTENCE_END.search(buffer[-1])
                        and CONTINUATION.match(head)
                        and not classify(head)):
                    emit(("p", " ".join(buffer)), buffer_page)
                    buffer, buffer_page = [], None

            for position, (line, indented) in enumerate(zip(texts, indents)):
                for md in table_after.pop(position, []):
                    if buffer:
                        emit(("p", " ".join(buffer)), buffer_page)
                        buffer, buffer_page = [], None
                    emit(("table", md), page_no)
                if is_noise(line):
                    continue
                hit = classify(line)
                stripped = line.strip()
                if hit:
                    if buffer:
                        emit(("p", " ".join(buffer)), buffer_page)
                        buffer, buffer_page = [], None
                    # A topic heading wrapped over two lines is one heading.
                    if (blocks and blocks[-1][0] == "h"
                            and blocks[-1][1][0] == 1 and hit[0] == 1):
                        prev = blocks.pop()[1]
                        hit = (1, f"{prev[1]} {hit[1]}")
                    # Signature blocks are set in a narrow column, so each
                    # word of the parties' names arrives as its own line --
                    # "AGRICULTURAL", "IMPLEMENT", "WORKERS" -- and only the
                    # merge above puts the name back together. Re-check it
                    # here or the rebuilt name becomes a heading after all.
                    if hit[0] == 1 and SIGNATURE.match(hit[1]):
                        continue
                    emit(("h", hit), page_no)
                else:
                    # A new paragraph starts on an indent or a "(a)--" marker.
                    # An indent only opens a new paragraph when the line
                    # before it finished a sentence. A lettered marker always
                    # does, whatever came before.
                    if buffer and (SUBSECTION.match(stripped)
                                   or (indented
                                       and SENTENCE_END.search(buffer[-1]))):
                        emit(("p", " ".join(buffer)), buffer_page)
                        buffer, buffer_page = [], None
                    if report and CANDIDATE.match(stripped):
                        candidates.append((i, stripped))
                    if not buffer:
                        buffer_page = page_no
                    buffer.append(stripped)

            # The buffer deliberately survives the page: the next page
            # decides whether this paragraph was finished or cut in half.

            print(f"  page {i}/{total}", end="\r", file=sys.stderr)

        if buffer:
            emit(("p", " ".join(buffer)), buffer_page)

    print(file=sys.stderr)
    # Title the articles LAST. A heading the book titles itself arrives over
    # two lines and is only whole once the wrap-merge above has joined them,
    # so enriching mid-stream pasted a contents-page title onto a heading
    # that was about to get its own: "Article III - Enrollment DURATION OF
    # BENEFITS". Only a heading still bare at the end needs the help.
    if article_titles:
        used = 0
        for i, (kind, payload) in enumerate(blocks):
            if kind != "h" or payload[0] != 1:
                continue
            bare = BARE_ARTICLE.match(payload[1])
            if not bare:
                continue
            title = article_titles.get(bare.group(1).upper())
            if title:
                blocks[i] = ("h", (1, f"{payload[1]} - {title}"))
                used += 1
        print(f"  titled {used} bare article heading(s) from the contents page",
              file=sys.stderr)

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
    ap.add_argument("--drop-lines", default=None, metavar="REGEX",
                    help="discard lines matching this pattern (running "
                         "headers and footers)")
    ap.add_argument("--strip-watermark", action="store_true",
                    help="drop characters larger than 40pt (a draft stamp "
                         "that text extraction otherwise injects into words)")
    ap.add_argument("--report", action="store_true",
                    help="list ALL-CAPS lines that did not match a heading pattern")
    ap.add_argument("--page-offset", type=int, default=None,
                    help="how far the PDF index runs ahead of the number "
                         "printed on the page; detected automatically when "
                         "not given, 0 disables")
    args = ap.parse_args()

    if not args.pdf.exists():
        sys.exit(f"No such file: {args.pdf}")

    out_path = args.out or args.pdf.with_suffix(".md")
    title = args.title or args.pdf.stem.replace("_", " ").replace("-", " ").title()

    print(f"Reading {args.pdf}", file=sys.stderr)
    drop_re = re.compile(args.drop_lines) if args.drop_lines else None
    blocks, candidates, empty_pages = extract(args.pdf, args.report, args.first_page,
                                              args.last_page, args.strip_watermark,
                                              drop_re, args.page_offset)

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
