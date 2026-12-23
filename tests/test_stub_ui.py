"""The pay stub page in a real browser, against the real server code.

Not part of ./check tests: needs playwright and a chromium. Run it with
python3 -m pytest tests/test_stub_ui.py. The numbers are invented.
"""
import json
import threading

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

from harness import load_main  # noqa: E402

BOXES = {"rate": "30", "cola_rate": "2", "straight": "40",
         "time_and_half": "2", "double": "8", "actual_hours": "50",
         "actual_amount": "1,500.00", "excess_hours": "9",
         "excess_amount": "270", "cola": "118", "shift_premium": "94.40",
         "total": "1982.40", "counted_absence": "0"}
DAYS = {"mon": 8, "tue": 8, "wed": 8, "thu": 8, "fri": 8, "sat": 2, "sun": 8}


@pytest.fixture
def page():
    main = load_main()
    main.RATE_PER_MIN = 1000
    srv = make_server("127.0.0.1", 0, main.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 360, "height": 740},
                                  has_touch=True, is_mobile=True)
        ctx.add_init_script(
            "localStorage.setItem('unionBuddyPlant', 'sterling-heights');"
            "localStorage.setItem('uawUnionBuddyHasVisited', 'true');"
            "window.marked = { parse: s => s };")
        # Only this server is reachable here; do not wait on the CDNs.
        ctx.route(lambda url: "127.0.0.1" not in url, lambda r: r.abort())
        ctx.set_default_timeout(5000)
        pg = ctx.new_page()
        pg.problems = []
        pg.on("pageerror", lambda e: pg.problems.append(str(e)))
        pg.goto(f"http://127.0.0.1:{srv.server_port}/")
        pg.wait_for_selector("#local-channels .rail-item", state="attached")
        yield pg
        assert pg.problems == []
        browser.close()
    srv.shutdown()


def nav(page, target):
    page.click("#mobile-menu-btn")
    page.wait_for_timeout(350)
    page.click(target)
    page.wait_for_timeout(350)


@pytest.fixture
def stub(page):
    nav(page, "#nav-stub")
    return page


def fill(page, **changes):
    for box, value in {**BOXES, **changes}.items():
        page.fill(f"#stub-{box}", value)
    for day, hours in DAYS.items():
        page.fill(f"#stub-day-{day}", str(hours))
    page.fill("#stub-start", "14:00")
    page.select_option("#stub-schedule", "regular")


def check(page):
    page.click("#stub-go")
    page.wait_for_selector("#stub-result:not([hidden])")
    return page.inner_text("#stub-result")


def test_the_page_opens_alone_and_leaves_cleanly(stub):
    assert stub.is_visible("#stub-form")
    assert stub.is_hidden(".chat-area") and stub.is_hidden(".chat-input-area")
    lit = stub.locator(".nav-menu .nav-item.active")
    assert lit.count() == 1 and "pay stub" in lit.inner_text()
    nav(stub, "#nav-updates")
    assert stub.is_hidden("#stub") and stub.is_visible("#updates")
    assert stub.locator(".nav-menu .nav-item.active").count() == 1
    nav(stub, "#nav-stub")
    assert stub.is_visible("#stub") and stub.is_hidden("#updates")
    nav(stub, "#nav-contract")
    assert stub.is_hidden("#stub") and stub.is_visible(".chat-area")


@pytest.mark.parametrize("view", ["#nav-stub", "#nav-updates"])
def test_a_new_conversation_brings_the_chat_back(page, view):
    nav(page, view)
    nav(page, "#new-chat")
    assert page.is_visible(".chat-area") and page.is_visible("#user-input")
    assert page.is_hidden("#stub") and page.is_hidden("#updates")


def test_nothing_is_wider_than_the_phone(stub):
    stub.click("#stub-add")
    wide = "document.getElementById('stub-scroll')"
    assert stub.evaluate(f"{wide}.scrollWidth <= {wide}.clientWidth")
    fill(stub, excess_amount="150")
    stub.fill(".stub-other input >> nth=0", "Overtime Adjustment")
    stub.fill(".stub-other input >> nth=1", "0")
    check(stub)
    assert stub.evaluate(f"{wide}.scrollWidth <= {wide}.clientWidth")


def test_a_correct_stub(stub):
    fill(stub)
    said = check(stub)
    assert "Everything adds up" in said and "Unofficial" in said
    assert stub.locator(".stub-matched li").count() == 8
    assert stub.is_hidden("#stub-form")


def test_a_short_stub_says_how_much_and_where(stub):
    fill(stub, shift_premium="", total="1888")
    said = check(stub)
    assert "One thing doesn't match" in said
    assert "$94.40 less" in said and "(85)" in said and "steward" in said
    assert "counted them as zero: Shift Premium." in said


def test_missing_boxes_are_pointed_at_and_keep_the_rest(stub):
    fill(stub, rate="", total="abc")
    stub.click("#stub-go")
    stub.wait_for_selector(".stub-bad")
    assert "2 boxes" in stub.inner_text("#stub-error")
    assert stub.evaluate("document.activeElement.id") == "stub-rate"
    assert stub.input_value("#stub-cola") == "118"
    stub.fill("#stub-rate", "30")
    stub.fill("#stub-total", "1982.40")
    assert "Everything adds up" in check(stub)
    stub.click("text=Change my numbers")
    assert stub.locator(".stub-bad").count() == 0


def test_a_holiday_week_through_the_page(stub):
    fill(stub, straight="32", time_and_half="4", actual_hours="44",
         actual_amount="1320", excess_hours="10", excess_amount="300",
         cola="108", shift_premium="86.40", total="2054.40",
         counted_absence="8")
    for day, hours in {**DAYS, "sat": 4, "sun": ""}.items():
        stub.fill(f"#stub-day-{day}", str(hours))
    stub.check("[data-holiday=fri]")
    stub.click("#stub-add")
    stub.fill(".stub-other input >> nth=0", "Holiday Pay")
    stub.fill(".stub-other input >> nth=1", "240")
    said = check(stub)
    assert "What we could check adds up" in said
    assert "Overtime by day" in stub.inner_text(".stub-matched")
    assert "Holiday Pay" in stub.inner_text(".stub-skipped")


def test_a_line_name_is_text_not_markup(stub):
    fill(stub, total="1987.40")
    stub.click("#stub-add")
    stub.fill(".stub-other input >> nth=0", "<img src=x onerror=boom()>")
    stub.fill(".stub-other input >> nth=1", "5")
    assert "<img" in check(stub)
    assert stub.locator("#stub-result img").count() == 0


def test_no_signal_keeps_the_numbers(stub):
    fill(stub)
    stub.route("**/stub-check", lambda r: r.abort())
    stub.click("#stub-go")
    stub.wait_for_selector("#stub-error:not([hidden])")
    assert "signal" in stub.inner_text("#stub-error")
    assert stub.input_value("#stub-rate") == "30"


def test_nothing_typed_is_kept_on_the_phone(stub):
    fill(stub, rate="31.17", actual_amount="1558.50")
    check(stub)
    kept = stub.evaluate("JSON.stringify([{...localStorage}, "
                         "{...sessionStorage}, document.cookie])")
    assert "31.17" not in kept and "1558" not in kept, json.loads(kept)
    stub.click("text=Clear everything")
    assert stub.input_value("#stub-rate") == ""
    assert stub.inner_text("#stub-result") == ""


# --- from the PDF ------------------------------------------------------
#
# Laid out where a real FCA statement puts things, positions and all. The
# person and every number are invented.

LINES = [("Overtime Adjustment", "", "", "$45.00"),
         ("Presence at Work", "", "", "$900.00"),
         ("Actual Pay", "50.00", "$1,500.00", "$61,000.00"),
         ("Excess Pay", "9.00", "$270.00", "$4,000.00"),
         ("COLA", "", "$118.00", "$3,000.00"),
         ("Shift Premium", "", "$94.40", "$4,000.00"),
         ("Holiday Pay", "", "", "$5,000.00"),
         ("Total", "", "$1,982.40", "$77,945.00")]
HOURS = [("Double Time", "8.00", "31.00"), ("Straight Time", "40.00", "1622.25"),
         ("Time & One Half", "2.00", "88.50")]


def pdf(path, *pages, title="Earnings", password=None):
    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    c = canvas.Canvas(str(path), pagesize=(595, 842), encrypt=password)
    for lines, hours in pages or [(LINES, HOURS)]:
        c.setFont("Helvetica", 9)
        c.drawString(319.7, 755, "PAT EXAMPLE-WORKER")
        for x, s in ((57.6, title), (158.7, "Hours"), (198.4, "Amount"),
                     (265.1, "YTD"),
                     (321.7, "Pay Statement and Employee Information")):
            c.drawString(x, 731, s)
        y = 718
        for name, *cells in lines:
            c.drawString(57.6, y, name)
            for right, s in zip((180, 240.9, 303.3), cells):
                c.drawRightString(right, y, s)
            if name == "Presence at Work":
                c.drawString(57.6, y - 9, "Award")
                y -= 9
            y -= 13
        # The deductions table under it has columns and a Total of its own.
        c.drawString(57.6, y - 4, "Before Tax Deductions")
        c.drawString(57.6, y - 17, "Total")
        c.drawRightString(240.9, y - 17, "$150.00")
        for y, name, value in ((679, "Benefit Period:",
                                "March 2, 2026 - March 8,"),
                               (670, "", "2026"), (644, "C-ID:", "7654321"),
                               (579, "Rate/Salary:", "$30.00"),
                               (553, "COLA:", "$2.00"),
                               (540, "PAA Paid:", "8.0")):
            c.drawString(321.7, y, name)
            c.drawString(409.1, y, value)
        c.drawString(535.4, 354, "YTD")
        for y, (name, now, ytd) in zip((341, 328, 315), hours):
            c.drawString(321.7, y, name)
            c.drawString(446.5, y, now)
            c.drawString(521.4, y, ytd)
        c.showPage()
    c.save()
    return str(path)


def swap(lines, **changes):
    """LINES with some rows replaced: Actual_Pay=("50.00", "$1", "$2")."""
    return [(name, *changes.get(name.replace(" ", "_"), cells))
            for name, *cells in lines]


def pick(page, path, until="Filled in"):
    page.set_input_files("#stub-file", path)
    page.wait_for_function(
        "t => document.getElementById('stub-read').textContent.includes(t)",
        arg=until, timeout=15000)
    return page.inner_text("#stub-read")


def test_a_pdf_fills_the_page_and_checks_out(stub, tmp_path):
    said = pick(stub, pdf(tmp_path / "a.pdf"))
    assert "March 2 to March 8, 2026" in said and "couldn't" not in said
    for box, value in BOXES.items():
        got = stub.input_value(f"#stub-{box}")
        assert float(got) == float(value.replace(",", "")), box
    # Year to date only, so not this week's.
    assert stub.locator(".stub-other").count() == 0
    for day, hours in DAYS.items():
        stub.fill(f"#stub-day-{day}", str(hours))
    stub.fill("#stub-start", "14:00")
    stub.select_option("#stub-schedule", "regular")
    assert "Everything adds up" in check(stub)


def test_the_file_never_leaves_the_phone(stub, tmp_path):
    sent = []
    stub.on("request", lambda r: sent.append((r.method, r.url,
                                              r.post_data or "")))
    pick(stub, pdf(tmp_path / "private.pdf"))
    assert sent and {m for m, _, _ in sent} == {"GET"}
    check(stub)
    posts = [body for m, _, body in sent if m == "POST"]
    assert len(posts) == 1
    for private in ("EXAMPLE", "7654321", "PDF", "private"):
        assert private not in posts[0]
        assert not any(private in url for _, url, _ in sent)


def test_the_next_stub_replaces_the_last_one(stub, tmp_path):
    fill(stub)
    stub.check("[data-holiday=mon]")
    lines = swap(LINES, Overtime_Adjustment=("", "-$12.00", "$45.00"),
                 Excess_Pay=("", "", "$4,000.00"),
                 Actual_Pay=("40.00", "$1,200.00", "$61,000.00"),
                 COLA=("", "$80.00", "$1"), Shift_Premium=("", "$64.00", "$1"),
                 Total=("", "$1,332.00", "$1"))
    pick(stub, pdf(tmp_path / "b.pdf", (lines, [
        ("Double Time", "", "31.00"), ("Straight Time", "40.00", "1622.25"),
        ("Time & One Half", "0.00", "88.50")])))
    assert stub.input_value("#stub-excess_hours") == ""
    assert stub.input_value("#stub-double") == ""
    assert stub.input_value("#stub-day-mon") == ""
    assert not stub.is_checked("[data-holiday=mon]")
    assert stub.input_value("#stub-start") == "14:00"
    assert stub.input_value(".stub-other input >> nth=0") == \
        "Overtime Adjustment"
    assert stub.input_value(".stub-other input >> nth=1") == "-12.00"
    assert "What we could check adds up" in check(stub)


def test_time_off_on_the_stub_is_left_for_the_member_to_say(stub, tmp_path):
    lines = swap(LINES, Holiday_Pay=("8.00", "$240.00", "$5,000.00"),
                 Total=("", "$2,222.40", "$1"))
    pick(stub, pdf(tmp_path / "c.pdf", (lines, HOURS)))
    assert stub.input_value("#stub-counted_absence") == ""
    assert stub.input_value(".stub-other input >> nth=0") == "Holiday Pay"


def test_a_reading_that_does_not_add_up_says_so(stub, tmp_path):
    lines = swap(LINES, COLA=("", "$11.80", "$1"))
    assert "don't add up" in pick(stub, pdf(tmp_path / "d.pdf",
                                            (lines, HOURS)))
    lines = swap(LINES, COLA=("", "$1I8.00", "$1"))
    said = pick(stub, pdf(tmp_path / "e.pdf", (lines, HOURS)), "COLA")
    assert "couldn't read COLA" in said
    assert stub.input_value("#stub-cola") == ""


@pytest.mark.parametrize("kind, words", [
    ("photo", "isn't a PDF"), ("scan", "picture of a stub"),
    ("password", "password"), ("other", "doesn't look like"),
    ("twice", "Actual Pay on it more than once"),
    ("no work", "no Actual Pay"), ("broken", "couldn't read that PDF"),
])
def test_what_cannot_be_read_says_why_and_changes_nothing(
        stub, tmp_path, kind, words):
    path = tmp_path / "x.pdf"
    if kind == "photo":
        path.write_bytes(b"\xff\xd8\xff\xe0 a photo")
    elif kind == "broken":
        path.write_bytes(b"%PDF-1.4 and then nothing")
    elif kind == "scan":
        canvas = pytest.importorskip("reportlab.pdfgen.canvas")
        c = canvas.Canvas(str(path))
        c.rect(10, 10, 100, 100)
        c.save()
    elif kind == "password":
        pdf(path, password="secret")
    elif kind == "other":
        pdf(path, title="Gross pay")
    elif kind == "twice":
        pdf(path, (LINES[:3] + LINES[2:], HOURS))
    else:
        pdf(path, (swap(LINES, Actual_Pay=("", "", "$61,000.00")), HOURS))
    stub.fill("#stub-rate", "31")
    pick(stub, str(path), words)
    assert stub.input_value("#stub-rate") == "31"
    # And it has to be possible to try again.
    if kind == "photo":
        pick(stub, pdf(tmp_path / "good.pdf"))
        assert stub.input_value("#stub-rate") == "30.00"


def test_two_stubs_in_one_file_reads_one_and_says_so(stub, tmp_path):
    said = pick(stub, pdf(tmp_path / "f.pdf", (LINES, HOURS), (LINES, HOURS)))
    assert "more pages" in said


def test_no_signal_for_the_reader_can_be_tried_again(stub, tmp_path):
    path = pdf(tmp_path / "g.pdf")
    stub.route("**/pdfjs/pdf.min.js", lambda r: r.abort())
    pick(stub, path, "Couldn't load the PDF reader")
    stub.unroute("**/pdfjs/pdf.min.js")
    pick(stub, path)
    assert stub.input_value("#stub-rate") == "30.00"


def test_clear_everything_clears_the_reading_too(stub, tmp_path):
    pick(stub, pdf(tmp_path / "h.pdf"))
    check(stub)
    stub.click("text=Clear everything")
    assert stub.inner_text("#stub-read") == ""
    assert stub.input_value("#stub-rate") == ""


def test_a_name_on_two_rows_is_one_line(stub, tmp_path):
    lines = swap(LINES, Presence_at_Work=("", "$900.00", "$900.00"),
                 Total=("", "$2,882.40", "$1"))
    pick(stub, pdf(tmp_path / "i.pdf", (lines, HOURS)))
    assert stub.locator(".stub-other").count() == 1
    assert stub.input_value(".stub-other input >> nth=0") == \
        "Presence at Work Award"
    assert stub.input_value("#stub-counted_absence") == "0"
