"""What Google Analytics is and is not told, in a real browser.

Not part of ./check tests. The site is served under its own address, since
counting.js runs nowhere else. Most of these replace Google's script with
nothing and look at what the page hands to it. One runs the real script and
looks at what it tries to send, because on 25 December those differed.
Nothing any of them does reaches Google's counts.
"""
import json
import re
import urllib.parse
import urllib.request

import pytest

pytest.importorskip("playwright.sync_api")
from conftest import nav  # noqa: E402
from harness import ROOT  # noqa: E402

SITE = "https://unionbuddy.app/"
ID = "G-TEST123456"
SENT = "JSON.stringify((window.dataLayer || []).map(a => [...a]))"


@pytest.fixture
def visit(page):
    """visit(id=..., setup=...) opens the site. Returns (page, seen)."""
    here = page.url
    seen = {"google": [], "chat": [], "sent": []}

    def go(google=ID, setup="", blocked=False, at="", script=""):
        def serve(route):
            url = route.request.url
            if "googletagmanager" in url:
                seen["google"].append(url)
                return route.fulfill(body=script,
                                     content_type="text/javascript")
            if "google" in url and "collect" in url:
                for line in (route.request.post_data or "").split("\r\n"):
                    seen["sent"].append(dict(urllib.parse.parse_qsl(
                        url.split("?", 1)[1] + "&" + line)))
                return route.fulfill(status=204)
            if not url.startswith(SITE):
                return route.abort()
            path = url[len(SITE):].split("#")[0]
            if blocked and path.startswith("counting.js"):
                return route.abort()
            if path == "chat":
                seen["chat"].append(route.request.headers)
                return route.fulfill(json={
                    "answer": "Nine days. SECRETANSWER", "citations": [],
                    "footnotes": []})
            if path == "feedback":
                return route.fulfill(json={"ok": True})
            if path in ("time-off", "podcast"):   # no database here
                return route.fulfill(status=503, json={"error": "x"})
            got = urllib.request.urlopen(here + path)
            body = got.read()
            if not path.split("?")[0]:
                body = with_id(body, google)
            route.fulfill(body=body, content_type=got.headers["Content-Type"])
        page.context.unroute_all()
        page.context.route("**/*", serve)
        if setup:
            page.context.add_init_script(setup)
        page.goto(SITE + at)
        page.wait_for_selector("#local-channels .rail-item", state="attached")
        return page, seen
    return go


def with_id(html, google):
    html, n = re.subn(rb'data-google="[^"]*"',
                      f'data-google="{google}"'.encode(), html)
    assert n == 1
    return html


def sent(page):
    return json.loads(page.evaluate(SENT))


def ask(page, words="SECRETQUESTION"):
    page.fill("#user-input", words)
    page.click("#send-button")
    page.wait_for_selector("text=SECRETANSWER")


def test_google_is_told_screens_and_nothing_else(visit):
    page, seen = visit(at="?q=SECRETLINK")
    assert seen["google"] == [f"https://www.googletagmanager.com/gtag/js?id={ID}"]
    ask(page)
    for target in ("#nav-timeoff", "#nav-stub", "#nav-room", "#nav-updates"):
        nav(page, target)
        # room.js needs Firebase, which is out of reach here, so its own
        # handler is not there to close the menu.
        page.evaluate("document.body.classList.remove('sidebar-open');"
                      "document.getElementById('sidebar')"
                      ".classList.remove('active')")
        page.wait_for_timeout(350)
    told = sent(page)
    assert told[0][:2] == ["consent", "default"]
    assert told[0][2] == {"ad_storage": "denied", "ad_user_data": "denied",
                          "ad_personalization": "denied",
                          "analytics_storage": "granted"}
    # All of it before 'js', which is when the tag may start itself.
    assert [x[0] for x in told[:4]] == ["consent", "set", "set", "js"]
    assert told[1][1] == {
        "send_page_view": False, "allow_google_signals": False,
        "allow_ad_personalization_signals": False, "page_referrer": ""}
    assert told[2][1] == {"page_title": "Contract answers",
                          "page_location": SITE}
    assert [x[1] if x[0] == "event" else x[1]["page_title"]
            for x in told[4:]] == [
        "Contract answers", "page_view", "question_answered",
        "My time off", "page_view", "Check my pay stub", "page_view",
        "Plant updates", "page_view"]
    said = json.dumps(told).lower()
    for leak in ("secret", "sterling", "1700", "chat", "room"):
        assert leak not in said


def test_what_the_real_script_sends(visit):
    """Google changes this script without telling anybody."""
    ours = re.search(r'data-google="(G-[A-Z0-9]{10})"',
                     (ROOT / "unionbuddy.app" / "index.html").read_text())
    assert ours, "no measurement ID in index.html"
    try:
        script = urllib.request.urlopen(
            f"https://www.googletagmanager.com/gtag/js?id={ours.group(1)}",
            timeout=20).read().decode()
    except OSError as e:
        pytest.skip(f"Google is out of reach here: {e}")
    page, seen = visit(google=ours.group(1), script=script,
                       at="?q=SECRETLINK")
    page.wait_for_timeout(2500)
    page.tap("#user-input")
    page.keyboard.type("SECRETQUESTION 586-555-0100 secret@example.com")
    page.tap("#send-button")
    page.wait_for_selector("text=SECRETANSWER")
    nav(page, "#nav-stub")
    page.wait_for_timeout(8000)
    assert [(x["en"], x["dl"], x["dt"]) for x in seen["sent"]] == [
        ("page_view", SITE, "Contract answers"),
        ("question_answered", SITE, "Contract answers"),
        ("page_view", SITE + "check-my-pay-stub", "Check my pay stub")]
    said = json.dumps(seen["sent"]).lower()
    for leak in ("secret", "586", "example.com", "sterling"):
        assert leak not in said
    # No Google signals, no personalized ads.
    assert {(x["ngs"], x["npa"]) for x in seen["sent"]} == {("1", "1")}
    page.evaluate("document.getElementById('count-me').click()")
    count = len(seen["sent"])
    nav(page, "#nav-contract")
    page.wait_for_timeout(8000)
    assert len(seen["sent"]) == count
    assert page.evaluate("document.cookie") == ""


def test_a_rating_is_counted_without_its_words(visit):
    page, _ = visit()
    ask(page)
    page.click(".feedback-btn")
    page.click('.rating-btn[data-rating="1"]')
    page.fill("#feedback-text", "SECRETCOMMENT")
    page.click("#submit-feedback")
    page.wait_for_selector(".toast")
    assert sent(page)[-1] == ["event", "answer_rated", {"helped": "no"}]


def test_the_switch_stops_both_counts_and_is_remembered(visit):
    page, seen = visit()
    page.evaluate("document.cookie = '_ga=GA1.1.1; path=/';"
                  "document.cookie = '_ga_TEST123456=x; path=/'")
    nav(page, "#nav-privacy")
    assert page.is_visible("#privacy-google")
    page.click(".count-me")
    assert page.evaluate("document.cookie") == ""
    assert page.evaluate(f"window['ga-disable-{ID}']") is True
    before = len(sent(page))
    nav(page, "#nav-contract")
    ask(page)
    assert len(sent(page)) == before
    assert seen["chat"][-1].get("x-not-counted") == "1"
    page.reload()
    page.wait_for_selector("#local-channels .rail-item", state="attached")
    assert len(seen["google"]) == 1 and sent(page) == []
    nav(page, "#nav-privacy")
    assert not page.is_checked("#count-me")
    page.click(".count-me")
    assert len(seen["google"]) == 2
    nav(page, "#nav-contract")
    ask(page)
    assert "x-not-counted" not in seen["chat"][-1]


@pytest.mark.parametrize("how", [
    {"google": ""},
    {"setup": "Object.defineProperty(navigator, 'globalPrivacyControl',"
              "{ value: true });"}])
def test_nothing_loads_when_it_is_not_set_up_or_not_wanted(visit, how):
    page, seen = visit(**how)
    ask(page)
    assert seen["google"] == [] and sent(page) == []
    nav(page, "#nav-privacy")
    # The page speaks of Google Analytics only once there is any.
    assert page.is_visible("#privacy-google") == ("setup" in how)


def test_the_site_works_when_a_blocker_removes_the_file(visit):
    page, seen = visit(blocked=True)
    ask(page)
    assert seen["google"] == []
    nav(page, "#nav-timeoff")
    nav(page, "#nav-privacy")
    assert page.is_visible("#privacy h2")


def test_privacy_has_an_address_and_a_door(visit):
    page, _ = visit(at="#privacy")
    assert page.is_visible("#privacy") and page.is_hidden("#chat")
    nav(page, "#nav-contract")
    assert page.is_hidden("#privacy")
    page.click(".chat-footer .quiet-link")
    assert page.is_visible("#privacy")
    box = page.eval_on_selector("#privacy .shelf-body",
                                "e => [e.scrollWidth, e.clientWidth]")
    assert box[0] <= box[1]


def test_the_gear_opens_the_settings(page):
    page.click("#mobile-settings-btn")
    page.wait_for_timeout(400)
    for target in ("#plant-selector", ".language-selector", "#nav-privacy"):
        box = page.locator(target).bounding_box()
        assert box["x"] >= 0 and box["y"] + box["height"] <= 740
    page.click("#nav-privacy")
    page.wait_for_timeout(400)
    assert page.is_visible("#privacy")
    assert page.locator("#nav-privacy").bounding_box()["x"] < 0


def test_nowhere_but_the_real_address(page):
    here = page.url
    html = with_id(urllib.request.urlopen(here).read(), ID)
    page.context.route(here, lambda r: r.fulfill(
        body=html, content_type="text/html"))
    page.goto(here)
    assert page.get_attribute("[data-google]", "data-google") == ID
    assert page.evaluate("window.dataLayer") is None
