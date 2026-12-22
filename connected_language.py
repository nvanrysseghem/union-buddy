"""Turn the agreement's own cross-reference table into retrieval metadata.

Pages 192-195 of the national agreement are a table the UAW published
with the 2023 CBA: for each section, which other sections and letters
have to be read alongside it. Section 61, indefinite layoffs, is not
complete without 47, 50, 51, 57 and 58.

The bot could not do this. It follows "Section (95)" when the sentence
says so, but nothing in the text of Section 61 mentions 47; the
connection lives only in this table. So the table is worth more as a
lookup than as something to embed -- a row of numbers retrieves badly
and answers nothing, while as metadata it completes answers the member
would otherwise get half of.

Those pages are scanned, upside down, and read by OCR, which means every
number here was guessed by a machine. A wrong digit sends a member to
the wrong clause with full confidence, so nothing is trusted until
`verify` has matched it against the books already in the index.

    python3 connected_language.py parse connected-language-RAW.txt
    python3 connected_language.py verify
"""
import argparse
import json
import re
import sys
from pathlib import Path

OUT = Path("connected_language.json")

# The three blocks the table is divided into, each listing a different
# kind of thing on the left-hand side.
BLOCKS = {"Sections": "section", "Letters": "letter", "MOU": "mou"}

# "Section 44 (a)", "Letter 69", "M-2 (3)" -- the left-hand entry.
ENTRY = re.compile(r"""^(?P<kind>Section|Letter|M)
                        [-\s]*
                        (?P<num>\d{1,3})
                        \s*
                        (?P<part>\([a-z0-9]{1,3}\)(?:\s*\([a-z0-9]{1,3}\))*)?
                        \s*
                        (?P<rest>.+)$""", re.VERBOSE)

# Where the reference list starts: a kind-word followed by a number.
REFS_START = re.compile(r"\b(?:Sections?|Letters?|M-\d)\b(?=[\s,]*\(?\d)")

# Inside the reference list: "Section 30, 34, 35, 36 and 37, Letter 6"
# carries its kind forward across the commas until the next kind-word.
REF_KIND = re.compile(r"\b(Sections?|Letters?|M)\b")
REF_NUM = re.compile(r"(\d{1,3})\s*((?:\([a-z0-9]{1,3}\)\s*)*)")

# Lines that are furniture rather than entries.
SKIP = re.compile(r"""^(=====\s*page|\s*$|Connected\s+Language|
                        Sections?$|Letters?$|MOU$|\d{1,4}$|[A-Za-z]$)""",
                  re.VERBOSE | re.IGNORECASE)

# "(c)" comes back as the copyright sign often enough to be worth
# naming. Normalised, not silently accepted: the row stays flagged.
OCR_FIXES = [("\u00a9", "(c)"), ("\u00ae", "(r)")]

# "Section 95 thru Section 102" is a range on the left-hand side, not a
# title and a reference. Eight sections share one row of connections.
RANGE = re.compile(r"""^Section\s+(?P<first>\d{1,3})\s+
                        (?:thru|through|to)\s+
                        (?:Section\s+)?(?P<last>\d{1,3})\s+
                        (?P<rest>.+)$""", re.VERBOSE | re.IGNORECASE)

# A title is Title Case and says something. These are the shapes OCR
# produces when it has mangled the line, and each one is a reason for a
# person to look rather than for this script to guess.
LOWER_START = re.compile(r"^[a-z]")
JUNK = re.compile(r"[^\x20-\x7e]")


# "Letter 73 paragraph 3" is ONE reference with a sub-location, not two.
# refs_from splits on the kind words and then takes every number in each
# piece, so the paragraph number became a reference of its own. Four rows
# did it, and all four are pay sections: (85) gained Letter 3, (86) and
# (87) gained Letter 1, (88) gained Letter 2.
#
# It was not merely noise. Letter 3 is the Employee Assistance Program,
# six chunks of it, and on 21 December a live "what is the shift premium
# for afternoons" spent about 8,000 of its 26,000 characters of context
# on it. MAX_CONNECTED is 2, so the ghost also took half the connected
# budget on every pay question -- Letters 205 and 271, the real
# connections on (85), could never both be reached.
PARAGRAPH = re.compile(
    r"\b(?:paragraphs?|paras?\.?)\s*(?:[ivxlcdm]+|\d{1,3})"
    r"(?:\s*\([a-z0-9]{1,3}\))?", re.I)


def refs_from(text):
    """Split "Section 30, 34, Letter 6" into typed references."""
    out, kind = [], None
    text = PARAGRAPH.sub(" ", text)
    for piece in re.split(r"(\b(?:Sections?|Letters?|M)\b)", text):
        if REF_KIND.fullmatch(piece or ""):
            kind = piece.lower().rstrip("s")
            continue
        if not kind:
            continue
        for num, part in REF_NUM.findall(piece or ""):
            out.append({"kind": kind, "num": num,
                        "part": part.strip() or None})
    return out


def parse_line(line, block):
    """One row of the table, or a reason it could not be read."""
    found, dropped = ENTRY.match(line), ""
    # OCR leaves specks in the left margin -- "L Section 79", "8 1 M-8".
    # The row behind them is real and worth keeping, so take a token or
    # two off the front and try again. It is flagged either way; this
    # only decides whether a person reviews the row or never sees it.
    if not found:
        head = line.split()
        for cut in (1, 2):
            if len(head) <= cut or len(head[cut - 1]) > 2:
                break
            retry = ENTRY.match(" ".join(head[cut:]))
            if retry:
                found, dropped = retry, " ".join(head[:cut])
                break
    if not found:
        return None, "does not start with a Section, Letter or M- entry"

    rest = found.group("rest")
    at = REFS_START.search(rest)
    # Some rows list nothing -- "Letter 179 Family Medical Leave Act of
    # 1993" stands alone. That is a row with no connections, not a row
    # that failed to parse, and it must not be thrown away: a later line
    # may be the rest of its title.
    title = (rest[:at.start()] if at else rest).strip(" .,-")
    refs = refs_from(rest[at.start():]) if at else []

    entry = {
        "kind": {"Section": "section", "Letter": "letter",
                 "M": "mou"}[found.group("kind")],
        "num": found.group("num"),
        "part": (found.group("part") or "").strip() or None,
        "title": title,
        "refs": refs,
        "block": block,
        "raw": line,
    }

    # Everything below is a reason to look, not a reason to discard. The
    # entry is kept either way; `verify` is what decides.
    why = []
    if dropped:
        why.append(f"ignored {dropped!r} in front of the entry")
    if not title:
        why.append("no title between the entry and its references")
    elif len(title) < 4:
        why.append(f"title is only {title!r}")
    elif LOWER_START.match(title):
        why.append(f"title starts lowercase: {title!r}")
    if JUNK.search(line):
        why.append("line contains characters OCR invented")
    if not refs:
        why.append("lists no connections")
    return entry, "; ".join(why) or None


def clean(line):
    for bad, good in OCR_FIXES:
        line = line.replace(bad, good)
    return line


def expand_range(line, block):
    """"Section 95 thru Section 102  Section 103" -> eight rows.

    The left-hand side is a range, so the row carries no title of its
    own and the title check has nothing to compare. Each number still
    has to exist, which is what verify is left to say.
    """
    found = RANGE.match(line)
    if not found:
        return None
    first, last = int(found.group("first")), int(found.group("last"))
    if not 0 < last - first < 40:
        return None
    at = REFS_START.search(found.group("rest"))
    if not at:
        return None
    refs = refs_from(found.group("rest")[at.start():])
    return [{"kind": "section", "num": str(n), "part": None,
             "title": None, "refs": refs, "block": block,
             "range": f"{first}-{last}", "raw": line}
            for n in range(first, last + 1)]


def parse(path):
    block, entries, flagged = None, [], []
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = clean(raw.strip())
        header = line.rstrip(":")
        if header in BLOCKS:
            block = BLOCKS[header]
            continue
        if SKIP.match(line):
            continue

        spread = expand_range(line, block)
        if spread:
            entries.extend(spread)
            flagged.append({"line": line,
                            "why": f"read as a range: sections "
                                   f"{spread[0]['num']}-{spread[-1]['num']} "
                                   f"share these connections"})
            continue

        entry, why = parse_line(line, block)
        if entry is None:
            # A title that ran onto a second line. Rejoin it rather than
            # lose the row -- but only onto a row still waiting for its
            # references, or an unrelated stray would be glued on.
            if entries and not entries[-1]["refs"] and not entries[-1].get("range"):
                prev = entries[-1]
                joined = f"{prev['raw']} {line}"
                retry, retry_why = parse_line(joined, prev["block"])
                if retry and retry["refs"]:
                    entries[-1] = retry
                    flagged.append({"line": joined,
                                    "why": "rejoined from two lines"})
                    continue
                prev["title"] = f"{prev['title']} {line}".strip()
                prev["raw"] = joined
                continue
            flagged.append({"line": line, "why": why})
            continue
        if why:
            entry["check"] = why
            flagged.append({"line": line, "why": why})
        entries.append(entry)
    return entries, flagged


def key(entry):
    return f"{entry['kind']}:{entry['num']}" + (
        entry["part"] or "")


def write(entries, flagged):
    OUT.write_text(json.dumps({
        "_comment": [
            "Cross-references the UAW published with the 2023 CBA, from",
            "pages 192-195 of the national agreement.",
            "",
            "NOT contract text and NOT shown to members. Retrieval uses it",
            "to pull in the sections an answer depends on.",
            "",
            "Those pages are scanned and upside down, so every number here",
            "came out of OCR. Run `connected_language.py verify` against",
            "the loaded books before trusting any of it.",
        ],
        "source": "National Agreement, pp. 184-187 (PDF 192-195)",
        "entries": entries,
    }, indent=2) + "\n", encoding="utf-8")

    print(f"\n{len(entries)} entries written to {OUT}")
    if flagged:
        print(f"{len(flagged)} line(s) need a person:\n")
        for f in flagged:
            print(f"  {f['why']}")
            print(f"    {f['line']}\n")


def load():
    if not OUT.exists():
        sys.exit(f"No {OUT}. Run `parse` first.")
    return json.loads(OUT.read_text(encoding="utf-8"))["entries"]


def book_sections():
    """{num: title} for every numbered section already in the index."""
    out = {}
    for f in sorted(Path("books").glob("*.chunks.json")):
        try:
            chunks = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for c in chunks:
            crumb = ((c.get("citation") or "").split(">")[-1]).strip()
            found = re.match(r"\((\d{1,3})\)\s*(.+)", crumb)
            if found:
                out.setdefault((c.get("source"), found.group(1)),
                               found.group(2).strip())
    return out


def words(s):
    return set(re.findall(r"[a-z]{3,}", (s or "").lower()))


def verify():
    """Check the OCR against the books rather than against the eye.

    A mis-read digit is the dangerous error: "Section 47" for "Section
    41" is spelled correctly, reads naturally, and sends a member to the
    wrong clause. But each row carries a title as well as a number, and
    the real title is already in the index -- so the two have to agree.
    """
    entries = load()
    known = book_sections()
    if not known:
        sys.exit("No books/*.chunks.json here -- run this where the books are.")

    titles = {num: t for (src, num), t in known.items()
              if src == "National Agreement"}
    if not titles:
        sys.exit("The National Agreement is not in books/. Load it first.")

    ok, mismatched, missing, dangling = [], [], [], []
    for e in entries:
        if e["kind"] != "section":
            continue
        real = titles.get(e["num"])
        if real is None:
            missing.append(e)
            continue
        # A row written as a range carries no title of its own, so there
        # is nothing to cross-check; that the number exists is all this
        # can confirm, and it just did.
        if e.get("range") or not e["title"]:
            ok.append(e)
            continue
        mine, theirs = words(e["title"]), words(real)
        if mine and theirs and mine & theirs:
            ok.append(e)
        else:
            e["_real"] = real
            mismatched.append(e)

    for e in entries:
        for r in e["refs"]:
            if r["kind"] == "section" and r["num"] not in titles:
                dangling.append((key(e), r["num"]))

    print(f"\n{len(ok)} of {len(ok) + len(mismatched) + len(missing)} "
          f"section entries match the book's own title.\n")

    if mismatched:
        print(f"TITLE MISMATCH -- the number is probably misread ({len(mismatched)}):")
        for e in mismatched:
            print(f"  table says  Section {e['num']}: {e['title']}")
            print(f"  book says   Section {e['num']}: {e['_real']}\n")

    if missing:
        print(f"NO SUCH SECTION in the national agreement ({len(missing)}):")
        for e in missing:
            print(f"  Section {e['num']}: {e['title']}")
        print()

    if dangling:
        print(f"REFERENCES A SECTION THAT IS NOT THERE ({len(dangling)}):")
        for owner, num in dangling:
            print(f"  {owner} -> Section {num}")
        print()

    if not (mismatched or missing or dangling):
        print("Nothing to check by hand.")
    return 1 if (mismatched or missing or dangling) else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("parse", help="OCR text -> connected_language.json")
    p.add_argument("raw", type=Path)
    sub.add_parser("verify", help="check it against the loaded books")
    args = ap.parse_args()

    if args.cmd == "parse":
        entries, flagged = parse(args.raw)
        write(entries, flagged)
        print("\nNow run: python3 connected_language.py verify")
    else:
        sys.exit(verify())


if __name__ == "__main__":
    main()
