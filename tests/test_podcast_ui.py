"""Drive the real page in a browser for the podcast rail entry.

The server side is covered by tests/test_main.py. What it cannot see is
whether the thing a member taps is wired to any of it: the kind the
server sends was dead code for a week because nothing in script.js read
it, and no server test could have caught that.

Not part of the normal run -- needs playwright and a chromium. Run it
with: python3 -m pytest tests/test_podcast_ui.py
"""
import http.server
import json
import threading
from functools import partial
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")
from playwright.sync_api import sync_playwright  # noqa: E402

SITE = Path(__file__).resolve().parent.parent / "unionbuddy.app"
SHAP = "sterling-heights"

# What main.podcast_answer() actually returns, pasted rather than
# imported: if the two drift apart, the browser test should be reading
# what the server really sends, not what the server also believes.
ANSWER = (
    "**October 2026 Plant Updates** — 2026-10-09\n\n"
    "- [01:13](https://www.youtube.com/watch?v=cp4kGfNyujs&t=73s) — "
    "EAP reps are confidential.\n"
    "- [32:36](https://www.youtube.com/watch?v=cp4kGfNyujs&t=1956s) — "
    "Grievances are not automatically won.\n\n"
    "[Watch the episode](https://www.youtube.com/watch?v=cp4kGfNyujs)\n\n"
    "That's a summary of what was said at the Local, not contract "
    "language, so it carries no citation."
)


MARKED_STUB = r"""
window.marked = { parse: (src) => src.split(/\n{2,}/).map(block => {
  const html = (t) => t
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2">$1</a>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  const lines = block.split('\n');
  if (lines.every(l => l.startsWith('- '))) {
    return '<ul>' + lines.map(l => '<li>' + html(l.slice(2)) + '</li>')
      .join('') + '</ul>';
  }
  return '<p>' + html(block) + '</p>';
}).join('') };
"""


@pytest.fixture(scope="module")
def site():
    handler = partial(http.server.SimpleHTTPRequestHandler,
                      directory=str(SITE))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.fixture
def page(site):
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context()
        ctx.add_init_script(
            f"localStorage.setItem('unionBuddyPlant', '{SHAP}');")
        # The real marked comes off a CDN this sandbox cannot reach, and
        # marked is not what is under test -- the wiring around it is.
        # Just enough markdown to produce the elements the page then has
        # to class, link and open correctly.
        ctx.add_init_script(MARKED_STUB)
        pg = ctx.new_page()

        def chat(route):
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"answer": ANSWER,
                                           "citations": [],
                                           "kind": "plant_info"}))
        pg.route("**/chat", chat)
        pg.goto(site + "/index.html")
        pg.wait_for_selector("#local-channels .rail-item")
        yield pg
        browser.close()


def ask_about_the_podcast(page):
    """Put a podcast question in the chat and wait for the answer.

    This used to be a tap on a rail entry. The entry is gone -- "Plant
    updates" in the nav does the same job and more, so it was two doors
    to one room -- but the chat still answers about any episode, and
    everything below is about that answer rather than about the door.
    """
    page.fill("#user-input", "What was on the latest podcast?")
    page.press("#user-input", "Enter")
    page.wait_for_selector(".message.assistant .message-text",
                           timeout=8000)


def test_asking_in_the_chat_puts_the_summary_there(page):
    ask_about_the_podcast(page)
    page.wait_for_selector(".message.assistant .message-text li",
                           timeout=8000)
    points = page.locator(".message.assistant .message-text li")
    assert points.count() == 2
    assert "EAP reps" in points.nth(0).inner_text()


def test_the_summary_is_marked_as_plant_information(page):
    """The gold rule and the label are the whole reason kind exists.

    Without them a summary of what people said sits in the same bubble
    as contract language and reads as though the books said it.
    """
    ask_about_the_podcast(page)
    page.wait_for_selector(".message.assistant.plant-info", timeout=8000)
    label = page.evaluate(
        "() => getComputedStyle("
        "document.querySelector('.message.assistant.plant-info .message-text'),"
        "'::before').content")
    assert "Plant information" in label, label


def test_a_timestamp_in_the_chat_lands_on_its_moment(page):
    ask_about_the_podcast(page)
    page.wait_for_selector(".message.assistant .message-text a", timeout=8000)
    first = page.locator(".message.assistant .message-text a").first
    assert first.get_attribute("href").endswith("&t=73s")
    # Followed in place this takes the conversation with it.
    assert first.get_attribute("target") == "_blank"
    assert "noopener" in (first.get_attribute("rel") or "")


def test_the_rail_no_longer_offers_the_podcast(page):
    """Two doors to one room. The nav entry is the better door."""
    page.wait_for_selector("#local-channels .rail-item")
    titles = page.locator("#local-channels .rail-title").all_text_contents()
    assert not any("podcast" in t.lower() for t in titles), titles
    # And every remaining channel entry really does leave the site.
    for i in range(page.locator("#local-channels .rail-item").count()):
        item = page.locator("#local-channels .rail-item").nth(i)
        assert item.evaluate("e => e.tagName") == "A"
        assert item.get_attribute("href")


def test_an_ordinary_answer_is_not_dressed_as_plant_information(page):
    """kind is absent on a contract answer, and must stay absent."""
    page.route("**/chat", lambda r: r.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"answer": "Paragraph (24) says so.",
                         "citations": []})))
    page.fill("#user-input", "what does the contract say about layoff")
    page.press("#user-input", "Enter")
    page.wait_for_selector(".message.assistant .message-text", timeout=8000)
    page.wait_for_timeout(600)
    assert page.locator(".message.assistant.plant-info").count() == 0


# ---------------------------------------------------------------------
# The shelf: every reviewed episode, as something to read through.
#
# Added 19 December. The server has served /podcast since the feature
# was built and nothing had ever called it -- October and the December
# episodes were all on file, all reviewed, and none of them reachable by
# a member except the newest. A server test cannot see that: the
# endpoint was correct the whole time. Only driving the page can.
# ---------------------------------------------------------------------

SHELF = {"episodes": [
    {"title": "Plant Conditions", "published": "2026-12-18",
     "url": "https://www.youtube.com/watch?v=cond", "topics": [],
     "bullets": [
         {"at": "1:42", "point": "The plant is idled for one week.",
          "key": True},
         {"at": "7:14", "point": "The committee is talking to management.",
          "key": False},
         {"at": "16:10", "point": "No Saturdays for the rest of the year.",
          "key": False}]},
    {"title": "Plant Benefits", "published": "2026-12-17",
     "url": "https://www.youtube.com/watch?v=ben", "topics": [],
     "bullets": [{"at": "0:55", "point": "Dental coverage.", "key": False}]},
]}


@pytest.fixture
def shelf(page):
    page.route("**/podcast", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(SHELF)))
    page.click("#nav-updates")
    page.wait_for_selector(".shelf-item")
    return page


def test_the_shelf_opens_and_takes_the_chat_off_screen(shelf):
    assert shelf.locator("#updates").is_visible()
    assert shelf.locator(".chat-area").is_hidden()
    assert shelf.locator(".chat-input-area").is_hidden()


def test_every_episode_is_listed_newest_first(shelf):
    names = shelf.locator(".shelf-name").all_text_contents()
    assert names == ["Plant Conditions", "Plant Benefits"], names


def test_an_episode_starts_closed_and_opens_on_tap(shelf):
    head = shelf.locator(".shelf-open").first
    assert head.get_attribute("aria-expanded") == "false"
    assert shelf.locator(".shelf-panel").first.is_hidden()
    head.click()
    assert head.get_attribute("aria-expanded") == "true"
    assert shelf.locator(".shelf-panel").first.is_visible()


def test_a_marked_point_leads_and_the_rest_are_behind_a_tap(shelf):
    shelf.locator(".shelf-open").first.click()
    panel = shelf.locator(".shelf-item").first
    assert panel.locator(".shelf-point").count() == 1
    assert "idled for one week" in panel.inner_text()
    assert "No Saturdays" not in panel.inner_text()

    panel.locator(".shelf-more").click()
    assert panel.locator(".shelf-point").count() == 3
    assert "No Saturdays" in panel.inner_text()
    # The control is gone once there is nothing left behind it.
    assert panel.locator(".shelf-more").count() == 0


def test_a_timestamp_lands_on_its_moment_and_keeps_the_app_open(shelf):
    shelf.locator(".shelf-open").first.click()
    at = shelf.locator(".shelf-at").first
    assert at.get_attribute("href") == \
        "https://www.youtube.com/watch?v=cond&t=102s"
    assert at.get_attribute("target") == "_blank"
    assert at.get_attribute("rel") == "noopener noreferrer"


def test_an_episode_with_nothing_held_back_offers_no_more_button(shelf):
    shelf.locator(".shelf-open").nth(1).click()
    second = shelf.locator(".shelf-item").nth(1)
    assert second.locator(".shelf-point").count() == 1
    assert second.locator(".shelf-more").count() == 0


def test_the_shelf_says_it_is_not_the_contract(shelf):
    assert "carry no citation" in shelf.locator("#updates-body").inner_text()


def test_the_lit_nav_entry_follows_the_view(shelf):
    active = shelf.locator(".nav-menu .nav-item.active")
    assert active.count() == 1
    assert "Plant updates" in active.inner_text()
    shelf.click("#nav-contract")
    active = shelf.locator(".nav-menu .nav-item.active")
    assert active.count() == 1
    assert "Contract benefits" in active.inner_text()


def test_leaving_the_shelf_puts_the_chat_back(shelf):
    shelf.click("#nav-contract")
    assert shelf.locator("#updates").is_hidden()
    assert shelf.locator(".chat-area").is_visible()


def test_the_member_chat_and_the_shelf_are_never_both_on_screen(shelf):
    """Open the room by hand, because room.js cannot run here.

    room.js imports Firebase from a CDN this sandbox blocks, so its
    listeners never attach and #room is hidden no matter what is
    clicked. The first version of this test clicked #nav-room and
    asserted #room was hidden afterwards -- which passed whatever the
    code did, including with the hiding deleted. Showing the section
    directly is the only way to prove the shelf puts it away.
    """
    shelf.evaluate("document.getElementById('room').hidden = false")
    assert shelf.locator("#room").is_visible()
    shelf.click("#nav-updates")
    assert shelf.locator("#room").is_hidden()
    assert shelf.locator("#updates").is_visible()


def test_a_failed_load_says_so_and_still_points_at_the_channel(page):
    page.route("**/podcast", lambda route: route.fulfill(status=503))
    page.click("#nav-updates")
    # Not ".shelf-note": the loading placeholder is one too, so waiting
    # on the class reads whichever arrives first and the test passes or
    # fails on how quick the fetch was.
    page.wait_for_selector(".shelf-note:not(.shelf-loading)")
    said = page.locator("#updates-body").inner_text()
    assert "Could not load" in said
    assert "YouTube" in said


def test_nothing_on_file_is_said_plainly(page):
    page.route("**/podcast", lambda route: route.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"episodes": []})))
    page.click("#nav-updates")
    page.wait_for_selector(".shelf-note:not(.shelf-loading)")
    assert "No summaries yet" in page.locator("#updates-body").inner_text()


def _sources(page, cites):
    page.unroute("**/chat")
    page.route("**/chat", lambda r: r.fulfill(
        status=200, content_type="application/json",
        body=json.dumps({"answer": "An answer.", "citations": [
            {"citation": f"{book} > {name}", "source": book, "page": 9,
             "text": f"The words of {name}.", "cited": cited}
            for book, name, cited in cites]})))
    page.fill("#user-input", "what does the contract say about layoff")
    page.press("#user-input", "Enter")
    page.wait_for_selector(".message.assistant .sources", timeout=8000)
    last = page.locator(".message.assistant").last
    # One line until it is opened: the footnotes already name the sections.
    assert last.locator(".sources").bounding_box()["height"] <= 52
    assert not last.locator(".source").first.is_visible()
    last.locator(".sources-open").evaluate("e => e.click()")
    return (last.locator(".sources-label").inner_text().lower(),
            last.locator(".source").all_inner_texts())


def test_only_cited_sections_are_listed_as_sources(page):
    label, chips = _sources(page, [
        ("National Agreement", "(79) Vacation Time Off", True),
        ("National Agreement", "(82) Jury Duty", False)])
    assert label == "read the section" and len(chips) == 1 and "(79)" in chips[0]


def test_an_answer_that_cites_nothing_does_not_claim_sources(page):
    label, chips = _sources(page, [
        ("National Agreement", "(79) Vacation Time Off", False),
        ("National Agreement", "(82) Jury Duty", False)])
    assert label == "see what i looked at" and len(chips) == 2


def test_the_same_section_name_in_two_books_is_two_sources(page):
    label, chips = _sources(page, [
        ("Exhibit A", "Section 3. Eligibility", True),
        ("Exhibit B", "Section 3. Eligibility", True)])
    assert label == "read the 2 sections" and len(chips) == 2


def test_a_follow_up_carries_the_sections_that_were_not_shown(page):
    _sources(page, [("National Agreement", "(79) Vacation Time Off", True),
                    ("National Agreement", "(82) Jury Duty", False)])
    sent = []
    page.on("request", lambda r: sent.append(r.post_data or "")
            if r.url.endswith("/chat") else None)
    page.wait_for_timeout(800)
    page.fill("#user-input", "say that simpler")
    page.press("#user-input", "Enter")
    page.wait_for_timeout(1500)
    assert sent and "Jury Duty" in sent[-1]
