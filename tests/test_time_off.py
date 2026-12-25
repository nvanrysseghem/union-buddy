"""Reading time off out of the contract's tables.

Laid out as the book has it; every date and number is invented.
"""
from datetime import date

import pytest

import time_off
from harness import FakeCollection, fake_db, load_main

TODAY = date(2031, 12, 24)
NA = "National Agreement"

# The real one has this blank heading.
HOLIDAYS = """(a)--The holidays are designated as:

|  |  |
| --- | --- |
| March 4, 2031 | Founders Day |
| December 24, 2031 | Winter Holiday Period |
| December 26, 2031 | Winter Holiday Period |
| January 19, 2032 | Dr. Example, Jr. Day |"""
MORE = "(b)--Whenever Founders Day falls on a Sunday, ask."

HOURS = """The basic payment shall be as follows:

| Seniority on May 1 of the Vacation Eligibility Year | Basic Payment in Lieu of Vacation With Pay | Basic Payment in Lieu of Paid Absence Allowance With Pay |
| --- | --- | --- |
| 0 but less than 2 years | 11 hours | 7 hours |
| 2 but less than 9 years | 22 hours | 13 hours |
| 9 or more years | 33.5 hours | 13 hours |"""
SHARES = """| Pay Periods Worked | Percentage of Payment |
| --- | --- |
| 26 or more | 100% |
| 25 | 90% |
| 24 | 80% |"""
YEARS = """| Eligibility Year | Payment Year |
| --- | --- |
| May 5, 2030 - May 4, 2031 | May 16, 2030 - May 9, 2031 |
| May 5, 2031 \u2013 May 3, 2032 | May 16, 2031 \u2013 May 8, 2032 |"""


def chunk(number, name, page, text):
    return {"source": NA, "page": page, "text": text,
            "citation": f"{NA} > PART > ({number}) {name}"}


def book(**changes):
    text = dict(holidays=HOLIDAYS, more=MORE, hours=HOURS, shares=SHARES,
                years=YEARS)
    text.update(changes)
    return {
        "79": [chunk(79, "Vacation Time Off", 79, "Ask before June 9.")],
        "95": [chunk(95, "Holidays Designated", 93, text["holidays"]),
               chunk(95, "Holidays Designated", 95, text["more"])],
        "104": [chunk(104, "Payment Schedules", 100, text["hours"]),
                chunk(104, "Payment Schedules", 102, text["shares"]),
                chunk(104, "Payment Schedules", 103, text["years"])]}


def build(today=TODAY, **changes):
    said = []
    page = time_off.build(book(**changes), today, said.append)
    page["said"] = said
    return page


def test_the_whole_page():
    page = build()
    assert page["said"] == []
    # Today counts, and the first row of a table with a blank heading is a
    # holiday like any other.
    assert page["holidays"] == {"page": 93, "last": "2032-01-19", "days": [
        {"date": "2031-12-24", "name": "Winter Holiday Period"},
        {"date": "2031-12-26", "name": "Winter Holiday Period"},
        {"date": "2032-01-19", "name": "Dr. Example, Jr. Day"}]}
    assert len(build(date(2031, 1, 1))["holidays"]["days"]) == 4
    assert page["hours"]["counted"].startswith("Seniority on May 1")
    assert page["hours"]["rows"] == [
        {"band": "0 but less than 2 years", "vacation": 11, "paa": 7},
        {"band": "2 but less than 9 years", "vacation": 22, "paa": 13},
        {"band": "9 or more years", "vacation": 33.5, "paa": 13}]
    assert [r["percent"] for r in page["shares"]["rows"]] == [
        "100%", "90%", "80%"]
    assert page["year"] == {"page": 103,
                            "eligibility": ["2031-05-05", "2032-05-03"],
                            "payment": ["2031-05-16", "2032-05-08"]}


def test_the_columns_are_told_apart_by_their_headings():
    lines = HOURS.split("\n")
    flipped = "\n".join(
        "|".join([c[0], c[1], c[3], c[2], c[4]]) if len(c) == 5 else line
        for line, c in ((x, x.split("|")) for x in lines))
    assert build(hours=flipped)["hours"]["rows"] == build()["hours"]["rows"]


@pytest.mark.parametrize("part, name, broken", [
    # Holidays
    ("holidays", "holidays", HOLIDAYS.replace("March 4, 2031", "March 2031")),
    ("holidays", "holidays", HOLIDAYS.replace("December 26, 2031",
                                              "December 36, 2031")),
    ("holidays", "holidays", HOLIDAYS.replace("January 19, 2032",
                                              "January 19, 2031")),
    ("holidays", "holidays", HOLIDAYS.replace("| Founders Day |", "|  |")),
    ("holidays", "holidays", "Nothing here."),
    # Hours: a band missing from the middle, the start and the end
    ("hours", "hours", HOURS.replace(
        "| 2 but less than 9 years | 22 hours | 13 hours |\n", "")),
    ("hours", "hours", HOURS.replace(
        "| 0 but less than 2 years | 11 hours | 7 hours |\n", "")),
    ("hours", "hours", HOURS.replace(
        "\n| 9 or more years | 33.5 hours | 13 hours |", "")),
    ("hours", "hours", HOURS.replace("22 hours", "22 or so")),
    ("hours", "hours", HOURS.replace("Vacation With Pay", "X With Pay")),
    ("hours", "hours", HOURS + "\n\n" + HOURS.replace("22", "23")),
    ("shares", "shares", SHARES.replace("| 25 | 90% |\n", "")),
    ("shares", "shares", SHARES.replace("90%", "ninety")),
    ("years", "year", YEARS.split("\n| May 5, 2031")[0]),
    ("years", "year", "Nothing here."),
])
def test_a_table_that_is_not_whole_is_left_off_and_said(part, name, broken):
    page = build(**{part: broken})
    assert page[name] is None and len(page["said"]) == 1
    # Everything else still stands.
    assert all(page[n] for n in ("holidays", "hours", "shares", "year")
               if n != name)
    # And what was in the broken table can still be read in the section.
    if "|" in broken:
        number = 1 if part == "holidays" else 2
        assert "|" in page["sections"][number]["text"]


def test_a_seam_between_chunks_is_not_read_twice():
    tail = "| January 19, 2032 | Dr. Example, Jr. Day |"
    page = build(more=f"|  |  |\n| --- | --- |\n{tail}\n\n{MORE}",
                 shares=HOURS + "\n\n" + SHARES)
    assert len(page["holidays"]["days"]) == 3 and page["said"] == []
    assert len(page["hours"]["rows"]) == 3
    twice = time_off.words([{"text": "One.\n\nTwo."},
                            {"text": "Two.\n\nThree."}, {}], False)
    assert twice == "One.\n\nTwo.\n\nThree."


def test_the_words_come_without_the_tables_already_shown():
    s79, s95, s104 = build()["sections"]
    assert s79 == {"number": "79", "title": "Vacation Time Off", "page": 79,
                   "text": "Ask before June 9.", "tables_above": False}
    assert s95["text"] == ("(a)--The holidays are designated as:\n\n" + MORE)
    assert "|" not in s104["text"]
    assert s95["tables_above"] and s104["tables_above"]
    # One table of (104) unread: its section keeps them all, and says so.
    assert not build(years="x")["sections"][2]["tables_above"]


def test_after_the_last_holiday_the_list_is_empty_not_missing():
    page = build(date(2032, 2, 1))
    assert page["holidays"]["days"] == []
    assert page["holidays"]["last"] == "2032-01-19"


# --- the endpoint -------------------------------------------------------

def serve(sections, **more):
    main = load_main()
    docs = {f"{n}-{i}": c for n, cs in sections.items()
            for i, c in enumerate(cs)}
    docs.update(more)
    main.db = fake_db(FakeCollection(docs=docs))
    main._index_cache.update(at=0, sources=[], sections={})
    main._time_off_cache.update(at=None, sections=None)
    return main


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(load_main(), "RATE_PER_MIN", 1000)
    yield
    main = load_main()
    main._index_cache.update(at=0, sources=[], sections={})
    main._time_off_cache.update(at=None, sections=None)


def test_the_endpoint_reads_the_national_agreement_only():
    other = {"source": "LMA Book", "page": 9, "text": HOURS,
             "citation": "LMA Book > (104) Something Else"}
    got = serve(book(), other=other).app.test_client().get("/time-off")
    assert got.status_code == 200
    page = got.get_json()
    assert len(page["hours"]["rows"]) == 3
    assert got.headers["Cache-Control"] == "no-store"


def test_a_chunk_that_will_not_load_is_an_error_not_a_shorter_list(
        monkeypatch):
    main = serve(book())
    real = main.load_chunk
    monkeypatch.setattr(main, "load_chunk",
                        lambda i: None if i == "95-1" else real(i))
    client = main.app.test_client()
    assert client.get("/time-off").status_code == 503
    # And is not remembered as the answer.
    monkeypatch.setattr(main, "load_chunk", real)
    assert client.get("/time-off").status_code == 200


def test_no_section_and_no_index_say_try_again():
    sections = book()
    del sections["95"]
    got = serve(sections).app.test_client().get("/time-off")
    assert got.status_code == 503 and "contract" in got.get_json()["error"]


def test_the_sections_are_fetched_once(monkeypatch):
    main = serve(book())
    asked = []
    real = main.load_chunk
    monkeypatch.setattr(main, "load_chunk",
                        lambda i: (asked.append(i), real(i))[1])
    client = main.app.test_client()
    client.get("/time-off")
    client.get("/time-off")
    assert len(asked) == 6


def test_the_check_says_all_read_only_when_it_was():
    load_main()                 # sets the key that importing main.py wants
    import show_time_off
    said = []
    assert show_time_off.show(time_off.build(book(), TODAY), said.append)
    assert "ALL READ" in said[-1]
    page = time_off.build(book(shares="x"), TODAY)
    assert not show_time_off.show(page, said.append)
    assert "NOT READ: shares" in said[-1]


def test_every_loaded_book_has_its_cover():
    """A book stored under a new name would quietly lose its colour."""
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    loaded = set(re.findall(r'^  "[^":]+:\d+:\d+:[^:]*:([^"]+)"',
                            (root / "load-benefit-books.sh").read_text(), re.M))
    assert len(loaded) >= 6
    covers = (root / "unionbuddy.app" / "books.js").read_text()
    main = load_main()
    for name in (loaded | {"LMA Book"}) - main.PLANT_SPECIFIC:
        assert f"'{name}': {{" in covers, name
