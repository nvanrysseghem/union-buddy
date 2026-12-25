"""What the contract gives in time off, read straight out of its tables.

No model is involved. The holiday list, the vacation and PAA hours and the
vacation year dates are tables in sections (95) and (104), already in the
index, and this reads them. Nothing about the contract is written down here,
so a new agreement changes the page by being loaded.

The one thing worse than no answer is part of one that looks whole: a list
of holidays with one missing sends somebody to work on a day off, or leaves
them home on a work day. So every table has to pass a check that it is all
there -- holidays in order, seniority bands with no gap from zero up -- and
one that does not is left off and said to be. `./check timeoff` runs this
against the real index and prints what it got.
"""
import re
from datetime import date

BOOK = "National Agreement"
REQUESTS, HOLIDAYS, HOURS = "79", "95", "104"
SECTIONS = (REQUESTS, HOLIDAYS, HOURS)

MONTHS = ("january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december")
A_DATE = r"([A-Za-z]+)\s+(\d{1,2}),?\s+(20\d\d)"
DATE = re.compile(rf"^{A_DATE}$")
RANGE = re.compile(rf"^{A_DATE}\s*(?:-|\u2013|\u2014|to|through)\s*{A_DATE}$")
BAND = re.compile(r"^(\d+)\s+but\s+less\s+than\s+(\d+)(?:\s+years?)?$", re.I)
TOP_BAND = re.compile(r"^(\d+)\s+or\s+more(?:\s+years?)?$", re.I)
AMOUNT = re.compile(r"^(\d+(?:\.\d+)?)\s*(?:hours?)?$", re.I)
PERIODS = re.compile(r"^(\d+)(\s+or\s+more)?$", re.I)
PERCENT = re.compile(r"^(\d{1,3})\s*%$")

ROW = re.compile(r"^\s*\|.*\|\s*$")
RULE = re.compile(r"^\s*\|(?=.*-)[\s:|-]+\|\s*$")


class Unreadable(Exception):
    """A table is not there, or not all there."""


def _cells(line):
    return [re.sub(r"\s+", " ", c.replace("*", "")).strip()
            for c in line.strip().strip("|").split("|")]


def tables(chunks):
    """[(header, rows, page)] for every table, in reading order."""
    found = []
    for chunk in chunks:
        run = []
        for line in (chunk.get("text") or "").splitlines() + [""]:
            if ROW.match(line):
                run.append(line)
                continue
            if run:
                ruled = len(run) > 1 and RULE.match(run[1])
                header = _cells(run[0]) if ruled else []
                rows = [_cells(r) for r in (run[2:] if ruled else run)
                        if not RULE.match(r)]
                rows = [r for r in rows if any(r)]
                if rows:
                    found.append((header, rows, chunk.get("page")))
            run = []
    return found


def _date(month, day, year):
    try:
        return date(int(year), MONTHS.index(month.lower()) + 1, int(day))
    except ValueError:
        raise Unreadable(f"not a date: {month} {day}, {year}") from None


def holidays(chunks):
    """Every designated holiday in the agreement, as [(date, name)]."""
    out, page = [], None
    for _, rows, at in tables(chunks):
        dated = [DATE.match(r[0]) for r in rows]
        if not any(dated):
            continue
        page = page or at
        for row, m in zip(rows, dated):
            if not m or len(row) != 2 or not row[1]:
                raise Unreadable(f"a holiday row reads {row}")
            entry = (_date(*m.groups()), row[1])
            if entry in out:
                continue          # the seam where one chunk overlaps the next
            if out and entry[0] <= out[-1][0]:
                raise Unreadable(f"{row[0]} is out of order")
            out.append(entry)
    if not out:
        raise Unreadable("no holiday table")
    return out, page


def hours(chunks):
    """Vacation and PAA hours by seniority, from zero up with no gap."""
    picked = None
    for header, rows, page in tables(chunks):
        if not any(BAND.match(r[0]) for r in rows):
            continue
        # Which column is which comes from the heading, never the position.
        paa = [i for i, h in enumerate(header)
               if i and "paid absence" in h.lower()]
        vacation = [i for i, h in enumerate(header)
                    if i and "vacation" in h.lower() and i not in paa]
        if len(paa) != 1 or len(vacation) != 1:
            raise Unreadable(f"the hours table is headed {header}")
        if picked and picked[1] == rows:
            continue              # that seam again
        if picked:
            raise Unreadable("more than one hours table")
        picked = (header[0], rows, page, vacation[0], paa[0])
    if not picked:
        raise Unreadable("no hours table")

    counted, rows, page, vacation, paa = picked
    out, reach = [], 0
    for row in rows:
        band, top = BAND.match(row[0]), TOP_BAND.match(row[0])
        if reach is None or not (band or top) or len(row) <= max(vacation, paa):
            raise Unreadable(f"an hours row reads {row}")
        if int((band or top).group(1)) != reach:
            raise Unreadable(f"nothing between {reach} years and {row[0]}")
        amounts = [AMOUNT.match(row[i]) for i in (vacation, paa)]
        if not all(amounts):
            raise Unreadable(f"an hours row reads {row}")
        out.append({"band": row[0], "vacation": float(amounts[0].group(1)),
                    "paa": float(amounts[1].group(1))})
        reach = int(band.group(2)) if band else None
    if reach is not None:
        raise Unreadable(f"the hours table stops at {reach} years")
    return {"counted": counted, "rows": out, "page": page}


def shares(chunks):
    """How much of the hours a short year earns, one step at a time."""
    for header, rows, page in tables(chunks):
        read = [(PERIODS.match(r[0]), PERCENT.match(r[1]))
                for r in rows if len(r) == 2]
        if not any(a and b for a, b in read):
            continue
        if len(read) != len(rows) or not all(a and b for a, b in read):
            raise Unreadable("a row of the pay period table is unclear")
        steps = [int(a.group(1)) for a, _ in read]
        if (not read[0][0].group(2) or int(read[0][1].group(1)) != 100
                or steps != list(range(steps[0], steps[0] - len(steps), -1))):
            raise Unreadable(f"the pay period table runs {steps}")
        return {"rows": [{"periods": r[0], "percent": r[1]} for r in rows],
                "page": page}
    raise Unreadable("no pay period table")


def vacation_year(chunks, today):
    """The vacation year today falls in: when it is earned and when paid."""
    seen = False
    for _, rows, page in tables(chunks):
        for row in rows:
            spans = [RANGE.match(c) for c in row]
            if len(row) != 2 or not all(spans):
                continue
            seen = True
            days = [(_date(*m.groups()[:3]), _date(*m.groups()[3:]))
                    for m in spans]
            if days[0][0] <= today <= days[0][1]:
                return {"eligibility": [d.isoformat() for d in days[0]],
                        "payment": [d.isoformat() for d in days[1]],
                        "page": page}
    raise Unreadable("today is outside every vacation year listed" if seen
                     else "no vacation year table")


def words(chunks, drop_tables):
    """A section's own text, less the tables already shown above it.

    Chunks overlap: the last paragraph or two of one opens the next. Read
    end to end that is the same rule twice, so the repeat is taken out.
    """
    out = []
    for chunk in chunks:
        text = "\n".join(
            line for line in (chunk.get("text") or "").splitlines()
            if not (drop_tables and ROW.match(line)))
        paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        repeat = next((k for k in range(min(len(out), len(paras)), 0, -1)
                       if out[-k:] == paras[:k]), 0)
        out.extend(paras[repeat:])
    return "\n\n".join(out)


def build(sections, today, log=lambda *_: None):
    """The page. `sections` is {"79": [chunks], "95": ..., "104": ...}.

    A part that cannot be read whole is None, and its section keeps its
    tables in the text so nothing is lost with it.
    """
    def part(name, read, *args):
        try:
            return read(*args)
        except Unreadable as e:
            log(f"Time off: {name} left off the page: {e}")
            return None

    listed = part("holidays", holidays, sections[HOLIDAYS])
    earned = part("hours", hours, sections[HOURS])
    short = part("pay periods", shares, sections[HOURS])
    year = part("vacation year", vacation_year, sections[HOURS], today)

    text = []
    for number in SECTIONS:
        chunks = sections[number]
        whole = {REQUESTS: False, HOLIDAYS: listed is not None,
                 HOURS: None not in (earned, short, year)}[number]
        text.append({
            "number": number,
            "title": re.sub(r"^\(\d+\)\s*", "", (
                chunks[0].get("citation") or "").split(">")[-1].strip()),
            "page": chunks[0].get("page"),
            "text": words(chunks, whole),
            "tables_above": whole,
        })
    return {
        "book": BOOK,
        "today": today.isoformat(),
        "holidays": listed and {
            "page": listed[1],
            "last": listed[0][-1][0].isoformat(),
            "days": [{"date": d.isoformat(), "name": n}
                     for d, n in listed[0] if d >= today]},
        "hours": earned,
        "shares": short,
        "year": year,
        "sections": text,
    }
