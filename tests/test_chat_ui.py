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
    assert "isn\u2019t loaded" not in page.inner_text(".welcome-meta")
    page.select_option("#plant-now", "warren-truck")
    assert "Local 140" in page.inner_text(".mobile-title")
    assert page.input_value("#plant-selector") == "warren-truck"
    assert "isn\u2019t loaded yet" in page.inner_text(".welcome-meta")
    assert "isn\u2019t loaded yet" in page.inner_text(".toast")
    assert "No channel on file" in page.text_content("#local-channels")
    page.select_option("#plant-now", "sterling-heights")
    assert "Local 1700" in page.text_content("#plant-now-name")
    assert page.evaluate("localStorage.unionBuddyPlant") == "sterling-heights"


@pytest.mark.parametrize("width,where", [(360, "#plant-now"),
                                         (859, "#plant-now"),
                                         (860, "#plant-selector"),
                                         (1200, "#plant-selector")])
def test_there_is_one_place_to_pick_a_plant(page, width, where):
    page.set_viewport_size({"width": width, "height": 740})
    if width < 860:
        page.click("#mobile-menu-btn")
        page.wait_for_timeout(350)
    shown = [s for s in ("#plant-now", "#plant-selector")
             if page.is_visible(s)]
    assert shown == [where]
    page.select_option(where, "mack")
    assert page.evaluate("localStorage.unionBuddyPlant") == "mack"


@pytest.mark.parametrize("width", [320, 360, 1200])
def test_the_line_under_the_headline_stays_short(page, width):
    """It was six lines on a phone, above everything there is to tap."""
    page.set_viewport_size({"width": width, "height": 740})
    where = "#plant-now" if width < 860 else "#plant-selector"
    lines = """() => { const e = document.querySelector('.welcome-meta');
        return Math.round(e.getBoundingClientRect().height
                          / parseFloat(getComputedStyle(e).lineHeight)); }"""
    assert page.evaluate(lines) == 1
    page.select_option(where, "mack")
    assert page.evaluate(lines) <= 2
    assert "ask your committeeperson" in page.inner_text(".welcome-meta")


# --- new conversation ---------------------------------------------------

def later(page):
    """Answers wait until asked for. Returns let(words)."""
    waiting = []
    page.route("**/chat", lambda r: waiting.append(r))

    def let(words):
        for _ in range(50):
            if waiting:
                break
            page.wait_for_timeout(50)
        waiting.pop(0).fulfill(json={
            "answer": words, "citations": [], "footnotes": []})
        page.wait_for_timeout(300)
    return let


def put(page, words):
    page.fill("#user-input", words)
    page.click("#send-button")


def saved(page):
    return page.evaluate(
        "Object.fromEntries(JSON.parse(localStorage.unionBuddyChats || '[]')"
        ".map(c => [c.title, c.turns.map(t => t.text)]))")


def test_new_is_offered_only_when_there_is_something_to_leave(page):
    let = later(page)
    # Nothing asked: it would lead to where you are.
    assert page.is_hidden(".new-top")
    page.click("#mobile-menu-btn")
    page.wait_for_timeout(350)
    assert page.is_visible("#nav-contract")
    assert page.is_hidden(".new-chat-btn")
    page.click("#nav-contract")
    page.wait_for_timeout(350)
    put(page, "one")
    let("First answer.")
    title = page.locator(".mobile-title").bounding_box()
    assert title["x"] + title["width"] / 2 == pytest.approx(180, abs=1)
    assert page.is_visible(".new-top")
    # Another screen is not the chat, and coming back does not lose it.
    nav(page, "#nav-stub")
    assert page.is_hidden(".new-top")
    nav(page, "#nav-contract")
    assert page.is_visible("text=First answer.")
    page.click(".new-top")
    assert page.is_visible(".welcome-title") and page.is_hidden(".new-top")
    assert page.is_hidden("text=First answer.")


def test_a_computer_has_it_in_the_side_menu(page):
    let = later(page)
    page.set_viewport_size({"width": 1100, "height": 740})
    assert page.is_hidden(".new-chat-btn")
    put(page, "one")
    let("First answer.")
    page.click("#nav-stub")
    page.click(".new-chat-btn")
    assert page.is_visible(".welcome-title") and page.is_hidden("#stub")
    assert page.is_hidden(".new-chat-btn")


def test_an_answer_goes_to_the_conversation_that_asked(page):
    """It used to land in whichever conversation was on screen."""
    let = later(page)
    put(page, "first question")
    page.click(".new-top")
    let("Late answer.")
    assert page.is_hidden("text=Late answer.")
    assert page.is_visible(".welcome-title")
    assert saved(page) == {"first question": ["first question",
                                              "Late answer."]}
    # And the next one starts clean.
    put(page, "second question")
    let("Second answer.")
    page.wait_for_timeout(900)
    assert saved(page)["second question"] == ["second question",
                                              "Second answer."]
    # Opening an old conversation while waiting is the same mistake.
    put(page, "third question")
    page.evaluate("[...document.querySelectorAll('#recent-chats .rail-item')]"
                  ".find(b => b.textContent.includes('first')).click()")
    let("Third answer.")
    assert page.is_visible("text=Late answer.")
    assert page.is_hidden("text=Third answer.")
    kept = saved(page)
    assert kept["first question"] == ["first question", "Late answer."]
    assert kept["second question"][-1] == "Third answer."


def test_leaving_while_an_answer_is_being_written(page):
    let = later(page)
    put(page, "long one")
    let("\n\n".join(f"Part {n}." for n in range(1, 8)))
    assert page.is_visible("text=Part 1.")
    page.click(".new-top")
    page.wait_for_timeout(1200)
    assert page.is_visible(".welcome-title")
    assert page.is_hidden("text=Part 1.") and page.is_hidden("text=Part 3.")
    # All of it is kept, not only the part that had been drawn.
    assert saved(page)["long one"][1].endswith("Part 7.")
    assert page.get_attribute("#send-button", "aria-label") == "Send message"
    put(page, "next")
    let("Next answer.")
    assert page.is_visible("text=Next answer.")


def test_two_answers_being_written_do_not_mix(page):
    let = later(page)
    put(page, "long one")
    let("\n\n".join(f"Part {n}." for n in range(1, 8)))
    page.click(".new-top")
    put(page, "next")
    let("\n\n".join(f"Piece {n}." for n in range(1, 5)))
    page.wait_for_selector("text=Piece 4.")
    page.wait_for_timeout(900)
    assert page.locator(".message.assistant").count() == 1
    assert page.locator("text=/Part [0-9]/").count() == 0
    kept = saved(page)
    assert kept["long one"][1].endswith("Part 7.")
    assert kept["next"][1].endswith("Piece 4.") and len(kept["next"]) == 2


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


# --- citations as page numbers -----------------------------------------

LOCAL, NATIONAL = "Local 1700 Agreement", "National Agreement"
B8 = "(Exhibit B - Shift Preference - Non-Skilled, p. 8, Local 1700 Agreement)"
TWO = "(National Agreement, (104) Payment Schedules, p. 102; (95) Holidays, p. 93)"


def noted(page, html, answer, notes, cites):
    """Ask, and get this answer with these footnotes. `html` is what the
    markdown library makes of the text, given the text."""
    page.evaluate("f => { window.marked = { parse: eval(f) }; }", html)
    page.route("**/chat", lambda r: r.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"answer": answer, "footnotes": notes, "citations": [
            {"id": f"n-{i}", "citation": f"{b} > {s}", "source": b, "page": p,
             "text": t, "cited": True}
            for i, (b, s, p, t) in enumerate(cites)]})))
    page.fill("#user-input", "how much notice")
    page.press("#user-input", "Enter")
    page.wait_for_selector(".sources", timeout=9000)


PARAS = "t => t.split('\\n\\n').map(p => `<p>${p}</p>`).join('')"
CITES = [(LOCAL, "Exhibit B", 8, "Seven days."),
         (NATIONAL, "(104) Payment Schedules", 100, "First page. " * 60),
         (NATIONAL, "(104) Payment Schedules", 102, "Second page."),
         (NATIONAL, "(95) Holidays", 93, "The holidays.")]
NOTES = [{"text": B8, "notes": [{"label": "p. 8", "source": LOCAL,
                                 "of": [0]}]},
         {"text": TWO, "notes": [
             {"label": "p. 102", "source": NATIONAL, "of": [1, 2]},
             {"label": "p. 93", "source": NATIONAL, "of": [3]}]}]


def shift(page):
    noted(page, PARAS, f"Seven days. {B8}\n\nAnd hours. {TWO}\n\nUnofficial",
          NOTES, CITES)


def test_a_citation_is_a_page_number_and_not_a_line_of_text(page):
    shift(page)
    text = page.inner_text(".message.assistant .message-text")
    assert "Exhibit B" not in text and "Payment Schedules" not in text
    assert page.locator(".note").all_inner_texts() == ["p. 8", "p. 102",
                                                       "p. 93"]
    covers = page.locator(".note .book-cover").evaluate_all(
        "es => es.map(e => getComputedStyle(e).backgroundColor)")
    assert covers == ["rgb(152, 1, 45)", "rgb(159, 0, 58)", "rgb(159, 0, 58)"]
    assert "Local 1700 Agreement, p. 8" in page.get_attribute(
        ".note >> nth=0", "aria-label")
    assert page.evaluate(FAINT) == []


def test_tapping_one_opens_the_clause_under_that_sentence(page):
    shift(page)
    page.click(".note >> nth=0")
    panel = page.locator(".note-text")
    assert panel.count() == 1
    assert panel.evaluate("e => e.previousElementSibling.textContent"
                          ).startswith("Seven days.")
    said = panel.inner_text()
    assert "Local 1700 Agreement" in said and "Exhibit B" in said
    assert "Seven days." in said
    assert page.evaluate(FAINT) == []
    # Another one replaces it, and opens at the page that was cited.
    page.click(".note >> nth=1")
    assert panel.count() == 1 and "Payment Schedules" in panel.inner_text()
    seen = panel.evaluate("""p => { const h = p.querySelector('[data-page="102"]')
        .getBoundingClientRect(), b = p.getBoundingClientRect();
        return h.top >= b.top - 1 && h.bottom <= b.bottom + 1; }""")
    assert seen
    # The same one again shuts it.
    page.click(".note >> nth=1")
    assert panel.count() == 0
    assert page.locator(".note[aria-expanded=true]").count() == 0


def test_copy_and_reports_still_have_the_whole_citation(page):
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    shift(page)
    page.click(".note >> nth=0")
    page.click(".copy-btn")
    page.wait_for_selector(".toast.show")
    got = page.evaluate("navigator.clipboard.readText()")
    assert f"Seven days. {B8}\n\nAnd hours. {TWO}" in got
    assert "Read the section" not in got and got.count("Seven days.") == 1
    sent = []
    page.route("**/feedback", lambda r: (sent.append(r.request.post_data_json),
                                         r.fulfill(json={"ok": True})))
    page.click(".feedback-btn")
    page.click("[data-rating='2']")
    page.click("#submit-feedback")
    page.wait_for_timeout(300)
    assert B8 in sent[0]["answer"]


def test_a_note_in_a_list_opens_inside_its_own_bullet(page):
    noted(page, "t => `<ul><li>${t}</li><li>other</li></ul>`",
          f"Seven days. {B8}", NOTES[:1], CITES[:1])
    page.click(".note")
    assert page.locator("li").filter(has_text="Seven days.").locator(
        ".note-text").count() == 1


def test_an_answer_with_no_footnotes_is_shown_as_written(page):
    noted(page, PARAS, f"Seven days. {B8}", [], CITES[:1])
    assert B8 in page.inner_text(".message.assistant .message-text")
    assert page.locator(".note").count() == 0


def test_a_saved_chat_reopens_with_its_citations_written_out(page):
    """The clauses are not saved, so there would be nothing to open."""
    shift(page)
    page.click(".new-top")
    page.evaluate("document.querySelector('#recent-chats .rail-item').click()")
    page.wait_for_selector(".message.assistant")
    assert B8 in page.inner_text(".message.assistant .message-text")


def test_notes_fit_a_small_phone(page):
    page.set_viewport_size({"width": 320, "height": 640})
    shift(page)
    page.click(".note >> nth=1")
    chat = "document.getElementById('chat')"
    assert page.evaluate(f"{chat}.scrollWidth <= {chat}.clientWidth")


# --- the message box ----------------------------------------------------

def test_the_message_box_lines_up_and_has_no_scrollbar(page):
    """On a phone that shows scrollbars, an empty box had one: a grey strip
    beside the send button. Playwright hides them unless told not to."""
    browser = page.context.browser.browser_type.launch(
        ignore_default_args=["--hide-scrollbars"])
    ctx = browser.new_context(viewport={"width": 360, "height": 740})
    ctx.add_init_script("localStorage.setItem('uawUnionBuddyHasVisited', '1')")
    ctx.route(lambda url: "127.0.0.1" not in url, lambda r: r.abort())
    bars = ctx.new_page()
    bars.goto(page.url)
    strip = "e => e.offsetWidth - e.clientWidth"
    box = bars.locator("#user-input")

    def at(selector):
        return bars.locator(selector).bounding_box()
    assert box.evaluate(strip) == 0
    # Its left edge is the page's, its right side the send button's height.
    assert at(".input-container")["x"] == at(".doors")["x"]
    assert at(".input-container")["y"] == at("#send-button")["y"]
    assert at(".input-container")["height"] == at("#send-button")["height"]
    mic, whole = at("#voice-button"), at(".input-container")
    assert mic["width"] >= 44 and mic["height"] >= 44
    assert whole["x"] + whole["width"] - (mic["x"] + mic["width"]) <= 2
    # It grows without one, and gets one only when it stops growing.
    box.fill("one\ntwo\nthree")
    tall = at("#user-input")["height"]
    assert tall == 92 and box.evaluate(strip) == 0
    box.fill("line\n" * 12)
    assert at("#user-input")["height"] == 120 and box.evaluate(strip) > 0
    box.fill("")
    assert at("#user-input")["height"] == 48 and box.evaluate(strip) == 0
    browser.close()


def test_a_sent_question_leaves_the_box_one_line_tall(page):
    let = later(page)
    put(page, "a long one\nover\nthree lines")
    assert page.locator("#user-input").bounding_box()["height"] == 48
    let("Answer.")
