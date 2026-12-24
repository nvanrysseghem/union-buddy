"""The chat screen in a real browser: what is under an answer, the plant in
the header, reporting a bad answer, and whether it can all be read.

Not part of ./check tests. Run with python3 -m pytest tests/test_chat_ui.py
"""
import json

import pytest

pytest.importorskip("playwright.sync_api")
from conftest import nav  # noqa: E402

# marked 4.3.0's own output for an answer with a table, a list and a line.
ANSWER = """<p>You get <strong>four weeks</strong>.</p>
<table>
<thead>
<tr>
<th>Seniority</th>
<th>Vacation</th>
<th>PAA</th>
</tr>
</thead>
<tbody><tr>
<td>15 but less than 20 years</td>
<td>120 hours</td>
<td>40 hours</td>
</tr>
<tr>
<td>20 or more years</td>
<td>160 hours</td>
<td>40 hours</td>
</tr>
</tbody></table>
<p>(National Agreement (104) Payment Schedules, p. 100)</p>
<table>
<thead>
<tr>
<th></th>
<th></th>
</tr>
</thead>
<tbody><tr>
<td>December 24, 2026</td>
<td>Christmas Holiday Period</td>
</tr>
</tbody></table>
<ul>
<li>Ask before March 1.</li>
</ul>
<p><em>Unofficial</em></p>
"""
SENT = """Question: how much vacation do I get

You get four weeks.

- 15 but less than 20 years: Vacation 120 hours, PAA 40 hours
- 20 or more years: Vacation 160 hours, PAA 40 hours

(National Agreement (104) Payment Schedules, p. 100)

- December 24, 2026: Christmas Holiday Period

- Ask before March 1.

Unofficial

From Union Buddy (unionbuddy.app), """


def ask(page, html=ANSWER):
    page.evaluate("h => { window.marked = { parse: () => h }; }", html)
    page.route("**/chat", lambda r: r.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"answer": "one\n\ntwo\n\nthree\n\nfour",
                         "citations": []})))
    page.fill("#user-input", "how much vacation do I get")
    page.press("#user-input", "Enter")
    page.wait_for_selector(".message.assistant:not(.pending):not(.streaming)"
                           " .copy-btn", timeout=9000)


def test_copy_is_a_message_somebody_can_read(page):
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    ask(page)
    page.evaluate("""() => { window.wrote = 0;
        const w = navigator.clipboard.writeText.bind(navigator.clipboard);
        navigator.clipboard.writeText = (t) => { window.wrote += 1; return w(t); }; }""")
    page.click(".copy-btn")
    page.wait_for_selector(".toast.show")
    got = page.evaluate("navigator.clipboard.readText()")
    assert got.startswith(SENT), got
    assert page.evaluate("window.wrote") == 1    # once, however long it was


def test_share_sends_the_same_words_and_closing_it_is_not_an_error(page):
    page.add_init_script("""window.shared = [];
        navigator.share = async (d) => { window.shared.push(d);
          if (window.shared.length > 1) throw new DOMException('', 'AbortError'); };""")
    page.reload()
    page.wait_for_selector("#local-channels .rail-item", state="attached")
    ask(page)
    page.click(".share-btn")
    page.click(".share-btn")
    page.wait_for_timeout(200)
    shared = page.evaluate("window.shared")
    assert len(shared) == 2 and shared[0]["text"].startswith(SENT)
    assert page.locator(".toast").count() == 0


def test_no_share_button_where_there_is_nothing_to_share_to(page):
    page.add_init_script("delete Navigator.prototype.share;")
    page.reload()
    page.wait_for_selector("#local-channels .rail-item", state="attached")
    ask(page)
    assert page.locator(".share-btn").count() == 0


def test_a_bad_answer_can_be_reported_without_typing(page):
    ask(page)
    sent = []
    page.route("**/feedback", lambda r: (sent.append(r.request.post_data_json),
                                         r.fulfill(json={"ok": True})))
    page.click(".feedback-btn")
    assert page.is_hidden("#feedback-reasons")
    page.click("[data-rating='1']")
    page.check("text=Out of date")
    page.check("text=Something is missing")
    page.click("#submit-feedback")
    page.wait_for_selector(".toast.show")
    assert sent[0]["rating"] == "down"
    assert sent[0]["comment"] == "[Something is missing; Out of date] "
    assert sent[0]["question"] == "how much vacation do I get"
    # The next report starts clean, and praise has no reasons for being wrong.
    page.click(".feedback-btn")
    page.click("[data-rating='1']")
    page.check("text=Out of date")
    page.click("[data-rating='2']")
    assert page.is_hidden("#feedback-reasons")
    page.click("#submit-feedback")
    page.wait_for_timeout(300)
    assert sent[1]["rating"] == "up" and sent[1]["comment"] == ""


def test_the_plant_is_on_screen_and_changes_from_there(page):
    assert "Local 1700" in page.inner_text(".mobile-title")
    assert "your plant\u2019s local agreement" in page.inner_text(".welcome-meta")
    page.select_option("#plant-now", "warren-truck")
    assert "Local 140" in page.inner_text(".mobile-title")
    assert page.input_value("#plant-selector") == "warren-truck"
    assert "isn\u2019t loaded yet" in page.inner_text(".welcome-meta")
    assert "isn\u2019t loaded yet" in page.inner_text(".toast")
    assert "No channel on file" in page.text_content("#local-channels")
    # And from the menu, back into the header.
    page.click("#mobile-menu-btn")
    page.wait_for_timeout(350)
    page.select_option("#plant-selector", "sterling-heights")
    assert "Local 1700" in page.text_content("#plant-now-name")
    assert page.evaluate("localStorage.unionBuddyPlant") == "sterling-heights"


def test_the_plant_rides_along_on_the_question(page):
    page.select_option("#plant-now", "warren-truck")
    sent = []
    page.on("request", lambda r: sent.append(r.post_data_json)
            if r.url.endswith("/chat") else None)
    ask(page)
    assert sent[0]["plantLocation"] == "warren-truck"


def test_changing_plant_mid_conversation_keeps_the_conversation(page):
    ask(page)
    page.select_option("#plant-now", "warren-truck")
    assert page.locator(".message.assistant").count() == 1


def test_the_tour_asks_for_the_plant_instead_of_describing_where_it_is(page):
    page.add_init_script("localStorage.removeItem('uawUnionBuddyHasVisited');")
    page.reload()
    page.click("#next-step")
    page.click("#next-step")
    page.select_option("#tour-plant", "kokomo")
    page.click("#finish-tour")
    assert "Local 685" in page.inner_text(".mobile-title")


# --- can it be read ----------------------------------------------------

FAINT = r"""() => {
  const lum = c => { const v = c.match(/[\d.]+/g).map(Number).slice(0, 3)
    .map(x => (x /= 255) <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4);
    return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]; };
  const behind = e => { for (; e; e = e.parentElement) {
      const c = getComputedStyle(e).backgroundColor;
      if (!/, 0\)$|transparent/.test(c) && !c.startsWith('color(')) return c; }
    return 'rgb(10, 27, 40)'; };
  return [...document.querySelectorAll('body *')].filter(e =>
      !e.closest('.brand-mark') && [...e.childNodes].some(
        n => n.nodeType === 3 && n.textContent.trim()))
    .map(e => { const a = lum(getComputedStyle(e).color), b = lum(behind(e));
      return [(Math.max(a, b) + .05) / (Math.min(a, b) + .05),
              e.className || e.tagName, e.textContent.trim().slice(0, 40)]; })
    .filter(([r]) => r < 4.5).map(String); }"""


def test_no_text_is_too_faint_to_read(page):
    """4.5 to 1, the usual minimum. The chat room's privacy warning was 3.5."""
    assert page.evaluate(FAINT) == []
    ask(page)
    assert page.evaluate(FAINT) == []


def test_a_member_can_zoom_in(page):
    view = page.get_attribute("meta[name=viewport]", "content")
    assert "user-scalable" not in view and "maximum-scale" not in view
    # What zooms by itself is iOS, into any box with type under 16px.
    assert page.evaluate("""[...document.querySelectorAll(
        'textarea, select, input:not([type=checkbox]):not([type=file])')]
        .filter(e => parseFloat(getComputedStyle(e).fontSize) < 16)
        .map(e => e.id)""") == []


@pytest.mark.parametrize("width", [320, 360, 412])
def test_it_fits_a_small_phone(page, width):
    page.set_viewport_size({"width": width, "height": 640})
    page.select_option("#plant-now", "warren-stamping")   # a long name
    ask(page)
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    boxes = [page.locator(q).last.bounding_box() for q in
             (".copy-btn", ".feedback-btn", ".mobile-title")]
    for box in boxes:
        assert box["height"] >= 48 and box["x"] + box["width"] <= width
    nav(page, "#nav-updates")
    assert "Local 1700" in page.inner_text(".shelf-sub >> nth=0")
