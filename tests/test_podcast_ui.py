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


def entry(page):
    return page.locator("#local-channels .rail-item",
                        has_text="Local 1700 podcast")


def test_the_podcast_entry_is_a_button_not_a_link(page):
    """It stays on the site, so it must not look like it leaves.

    As an <a href> it would also open YouTube on middle-click and show a
    status-bar URL that is not where the tap goes.
    """
    el = entry(page)
    assert el.count() == 1
    assert el.evaluate("e => e.tagName") == "BUTTON"
    assert el.get_attribute("href") is None


def test_tapping_it_puts_the_summary_in_the_chat(page):
    entry(page).click()
    page.wait_for_selector(".message.assistant .message-text li", timeout=8000)
    points = page.locator(".message.assistant .message-text li")
    assert points.count() == 2
    assert "EAP reps" in points.nth(0).inner_text()


def test_the_summary_is_marked_as_plant_information(page):
    """The gold rule and the label are the whole reason kind exists.

    Without them a summary of what people said sits in the same bubble
    as contract language and reads as though the books said it.
    """
    entry(page).click()
    page.wait_for_selector(".message.assistant.plant-info", timeout=8000)
    label = page.evaluate(
        "() => getComputedStyle("
        "document.querySelector('.message.assistant.plant-info .message-text'),"
        "'::before').content")
    assert "Plant information" in label, label


def test_a_timestamp_lands_on_its_moment_and_keeps_the_app_open(page):
    entry(page).click()
    page.wait_for_selector(".message.assistant .message-text a", timeout=8000)
    first = page.locator(".message.assistant .message-text a").first
    assert first.get_attribute("href").endswith("&t=73s")
    # Followed in place this takes the conversation with it.
    assert first.get_attribute("target") == "_blank"
    assert "noopener" in (first.get_attribute("rel") or "")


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
