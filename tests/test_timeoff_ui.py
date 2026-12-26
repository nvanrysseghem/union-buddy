"""The My time off page, and sources in the books' colours, in a browser.

Not part of ./check tests. Dates are counted from today, because the page
is; the holidays and hours are invented.
"""
import json
from datetime import datetime, timedelta

import pytest

pytest.importorskip("playwright.sync_api")
from conftest import nav  # noqa: E402
from harness import load_main  # noqa: E402
from test_chat_ui import FAINT  # noqa: E402
from test_time_off import HOURS, MORE, SHARES, book, serve  # noqa: E402

MAIN = load_main()
NOW = datetime.now(MAIN.PLANT_TZ).date()


def day(n):
    d = NOW + timedelta(days=n)
    return f"{d:%B} {d.day}, {d.year}"


def dates(*rows):
    return "\n".join(["|  |  |", "| --- | --- |"]
                     + [f"| {day(n)} | {name} |" for n, name in rows])


YEAR = ("| Eligibility Year | Payment Year |\n| --- | --- |\n"
        f"| {day(-100)} - {day(200)} | {day(-90)} - {day(210)} |")
LIST = dates((-30, "Gone Day"), (10, "Winter Period"), (11, "Winter Period"),
             (14, "Winter Period"), (40, "Example Day"),
             (400, "Winter Period"))


@pytest.fixture
def off(page):
    """Open the page on a book. Returns (page, open)."""
    def go(**changes):
        serve(book(**{"holidays": LIST, "years": YEAR, **changes}))
        nav(page, "#nav-timeoff")
        page.wait_for_selector(".off-card")
        return page
    return go


def test_what_is_next_and_what_comes_after(off):
    page = off()
    hero = page.inner_text(".off-next")
    assert "Next holiday" in hero and "Winter Period" in hero
    assert "in 10 days" in hero and " and " in hero    # each day is named
    rows = page.locator(".off-list li").all_inner_texts()
    # The run is one entry; the same name a year on is another.
    assert len(rows) == 2
    assert "Example Day" in rows[0] and "Winter Period" in rows[1]
    assert "Gone Day" not in page.inner_text("#timeoff")
    assert page.locator("#timeoff .book-tag").first.inner_text() == \
        "National Agreement, Section (95), p. 93"


@pytest.mark.parametrize("away, says", [
    (0, "Today is a contract holiday"), (1, "tomorrow"), (2, "in 2 days")])
def test_today_and_tomorrow_are_called_that(off, away, says):
    page = off(holidays=dates((away, "Example Day")))
    assert says in page.inner_text(".off-next")


def test_picking_seniority_shows_the_hours_and_is_remembered(off):
    page = off()
    assert page.inner_text(".off-mine") == ""
    assert page.locator(".off-table tbody tr").count() == 3
    page.select_option("#off-band", "2 but less than 9 years")
    mine = page.inner_text(".off-mine")
    assert "22 hours" in mine and "2.8 eight-hour days" in mine
    assert "13 hours" in mine
    assert "2 but less than 9" in page.inner_text(".off-table .mine")
    nav(page, "#nav-contract")
    nav(page, "#nav-timeoff")
    page.wait_for_selector(".off-mine strong")
    assert page.input_value("#off-band") == "2 but less than 9 years"


def test_a_band_the_next_contract_drops_is_forgotten(off, page):
    page.evaluate("localStorage.unionBuddySeniority = '1 but less than 2 years'")
    off()
    assert page.input_value("#off-band") == ""


def test_a_part_that_could_not_be_read_says_so_and_asks_the_bot(off):
    page = off(hours=HOURS.replace(
        "| 2 but less than 9 years | 22 hours | 13 hours |\n", ""))
    text = page.inner_text("#timeoff")
    assert "couldn't read the hours table completely" in text
    assert page.locator(".off-table").count() == 0
    assert "Winter Period" in text              # the holidays still stand
    page.click(".off-unread .off-ask")
    assert page.is_visible(".chat-area") and page.is_hidden("#timeoff")
    page.wait_for_selector(".message.user")
    assert "How many vacation and PAA hours" in \
        page.inner_text(".message.user")


def test_the_rules_open_in_the_books_words(off):
    page = off()
    fold = page.locator(".off-fold", has_text="(95) Holidays Designated")
    assert "p. 93" in fold.locator("summary").inner_text()
    fold.locator("summary").click()
    assert fold.locator(".off-text").inner_text() == MORE
    assert "shown above" in fold.inner_text()
    edge = fold.locator(".off-text").evaluate(
        "e => getComputedStyle(e).borderLeftColor")
    assert edge == "rgb(159, 0, 58)"


def test_a_question_waits_if_an_answer_is_still_arriving(off):
    page = off()
    page.evaluate("""() => { const m = document.createElement('div');
        m.className = 'message assistant pending';
        document.getElementById('chat').appendChild(m); }""")
    page.click("text=When do I have to put in for vacation?")
    assert page.input_value("#user-input").startswith("When do I have to put")
    assert page.locator(".message.user").count() == 0


def test_no_signal_can_be_tried_again(off, page):
    page.route("**/time-off", lambda r: r.abort())
    nav(page, "#nav-timeoff")
    page.wait_for_selector("text=Try again")
    page.unroute("**/time-off")
    serve(book(holidays=LIST, years=YEAR))
    page.click("text=Try again")
    page.wait_for_selector(".off-next")


def test_the_welcome_screen_opens_both(page):
    serve(book(holidays=LIST, years=YEAR))
    page.click(".door >> text=My time off")
    page.wait_for_selector(".off-card")
    assert page.is_hidden(".chat-area")
    assert "My time off" in page.text_content(".nav-item.active")
    nav(page, "#nav-stub")
    assert page.is_visible("#stub") and page.is_hidden("#timeoff")
    nav(page, "#nav-updates")
    assert page.is_visible("#updates") and page.is_hidden("#stub")
    nav(page, "#nav-timeoff")
    assert page.is_visible("#timeoff") and page.is_hidden("#updates")
    nav(page, "#nav-contract")
    assert page.is_visible(".chat-area") and page.is_hidden("#timeoff")
    page.click(".door >> text=Check my pay stub")
    assert page.is_visible("#stub-form")


@pytest.mark.parametrize("width", [320, 360])
def test_it_fits_and_can_be_read(off, page, width):
    page.set_viewport_size({"width": width, "height": 700})
    off(shares=SHARES)
    page.select_option("#off-band", "9 or more years")
    page.evaluate("document.querySelectorAll('.off-fold')"
                  ".forEach(d => { d.open = true; })")
    body = "document.getElementById('timeoff-body')"
    assert page.evaluate(f"{body}.scrollWidth <= {body}.clientWidth")
    assert page.evaluate(FAINT) == []


# --- sources by book ----------------------------------------------------

def test_sources_sit_under_their_book_in_its_colour(page):
    cites = [("National Agreement", "(79) Vacation Time Off", 79),
             ("LMA Book", "(73) Pay Practices", 120),
             ("National Agreement", "(95) Holidays Designated", 93),
             ("Local 1700 Agreement", "Lunch", 4),
             ("A Book Nobody Added", "Something", 2)]
    page.route("**/chat", lambda r: r.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"answer": "An answer.", "citations": [
            {"citation": f"{b} > {s}", "source": b, "page": p,
             "text": "The words.", "cited": True} for b, s, p in cites]})))
    page.fill("#user-input", "how much vacation do I get")
    page.press("#user-input", "Enter")
    page.wait_for_selector(".sources", timeout=9000)
    # Shut, it is one line with the four covers on it.
    cover = "e => getComputedStyle(e).backgroundColor"
    assert page.locator(".sources-covers .book-cover").evaluate_all(
        f"es => es.map({cover})") == [
        "rgb(159, 0, 58)", "rgb(3, 83, 107)", "rgb(152, 1, 45)",
        "rgba(0, 0, 0, 0)"]
    page.click(".sources-open")
    groups = page.locator(".source-group")
    assert groups.locator(".book-tag").all_inner_texts() == [
        "National Agreement", "Letters, Memoranda and Agreements (LMA)",
        "Local 1700 Agreement", "A Book Nobody Added"]
    assert groups.nth(0).locator(".source").count() == 2
    cover = "e => getComputedStyle(e, '::before').backgroundColor"
    tags = page.locator(".source-group .book-tag")
    assert tags.nth(0).evaluate(cover) == "rgb(159, 0, 58)"
    assert tags.nth(1).evaluate(cover) == "rgb(3, 83, 107)"
    # The local's red is the national's, near enough. Its gold frame is not.
    frame = "e => getComputedStyle(e, '::before').outlineColor"
    assert tags.nth(2).evaluate(cover) == "rgb(152, 1, 45)"
    assert tags.nth(2).evaluate(frame) == "rgb(162, 145, 97)"
    assert tags.nth(0).evaluate(frame) == "rgba(0, 0, 0, 0)"
    # No cover on file: an outline, not somebody else's colour.
    assert tags.nth(3).evaluate(cover) == "rgba(0, 0, 0, 0)"
    # Opened, the clause is edged in the same colour, and the button is not
    # red, which would say National Agreement whatever it was.
    groups.nth(1).locator("summary").click()
    text = groups.nth(1).locator(".source-text")
    assert text.inner_text().split("\n")[0] == "Page 120"
    assert text.evaluate("e => getComputedStyle(e).borderLeftColor") == \
        "rgb(3, 83, 107)"
    assert groups.nth(1).locator("summary").evaluate(
        "e => getComputedStyle(e).backgroundColor") == "rgb(20, 22, 26)"
    assert page.evaluate(FAINT) == []


def cite(page, *parts):
    """An answer citing one section made of these (id, page, text, cut)."""
    page.route("**/chat", lambda r: r.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"answer": "An answer.", "citations": [
            {"id": i, "citation": "National Agreement > (104) Schedules",
             "source": "National Agreement", "page": p, "text": t,
             "cut": cut, "cited": True} for i, p, t, cut in parts]})))
    page.fill("#user-input", "how much vacation do I get")
    page.press("#user-input", "Enter")
    page.wait_for_selector(".sources", timeout=9000)
    page.click(".sources-open")
    return page.locator(".source-text")


def test_a_section_opens_whole_and_in_the_books_order(page):
    """Footnotes said pages 102 and 103; the button opened page 104, the
    piece the search happened to meet first."""
    text = cite(page,
                ("n-9", 104, "Last rule.", False),
                ("n-7", 102, "Seam.\n\n|  |  |\n| --- | --- |\n"
                             "| 26 or more | 100% |\n| 25 | 96% |", False),
                ("n-6", 100, "First rule.\n\nSeam.", False),
                ("n-8", 102, "Middle rule.", True))
    # The only section, so already open.
    assert text.is_visible()
    assert "p.100\u2013104" in page.inner_text("summary.source")
    assert text.locator("div, p, tr").all_inner_texts() == [
        "Page 100", "First rule.", "Seam.",
        "Page 102", "26 or more\t100%", "25\t96%", "Middle rule.",
        "There is more on this page in the book.",
        "Page 104", "Last rule."]
    assert page.evaluate(FAINT) == []


def test_contract_text_is_never_markup(page):
    text = cite(page, ("n-1", 5, "<img src=x>\n\n| <b>a</b> | b |\n"
                                 "| c | d |", False))
    assert "<img src=x>" in text.inner_text() and "<b>a</b>" in \
        text.inner_text()
    assert text.locator("img, b").count() == 0
