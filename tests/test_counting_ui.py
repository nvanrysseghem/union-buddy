"""What Google Analytics is and is not told, in a real browser.

Not part of ./check tests. The site is served under its own address, since
counting.js runs nowhere else, and Google's script is replaced by nothing:
what matters is what the page hands to it.
"""
import json
import urllib.request

import pytest

pytest.importorskip("playwright.sync_api")
from conftest import nav  # noqa: E402

SITE = "https://unionbuddy.app/"
ID = "G-TEST123456"
SENT = "JSON.stringify((window.dataLayer || []).map(a => [...a]))"


@pytest.fixture
def visit(page):
    """visit(id=..., setup=...) opens the site. Returns (page, seen)."""
    here = page.url
    seen = {"google": [], "chat": []}

    def go(google=ID, setup="", blocked=False, at=""):
        def serve(route):
            url = route.request.url
            if "googletagmanager" in url:
                seen["google"].append(url)
                return route.fulfill(body="", content_type="text/javascript")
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
                body = body.replace(b'data-google=""',
                                    f'data-google="{google}"'.encode())
            route.fulfill(body=body, content_type=got.headers["Content-Type"])
        page.context.unroute_all()
        page.context.route("**/*", serve)
        if setup:
            page.context.add_init_script(setup)
        page.goto(SITE + at)
        page.wait_for_selector("#local-channels .rail-item", state="attached")
        return page, seen
    return go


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
    config = next(x for x in told if x[0] == "config")[2]
    assert config["allow_google_signals"] is False
    assert config["allow_ad_personalization_signals"] is False
    assert config["send_page_view"] is False
    assert config["page_location"] == SITE
    assert [x[2].get("page_title", x[1]) for x in told if x[0] == "event"] == [
        "Contract answers", "question_answered", "My time off",
        "Check my pay stub", "Plant updates"]
    said = json.dumps(told).lower()
    for leak in ("secret", "sterling", "1700", "chat", "room"):
        assert leak not in said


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
    html = urllib.request.urlopen(here).read().replace(
        b'data-google=""', f'data-google="{ID}"'.encode())
    page.context.route(here, lambda r: r.fulfill(
        body=html, content_type="text/html"))
    page.goto(here)
    assert page.get_attribute("[data-google]", "data-google") == ID
    assert page.evaluate("window.dataLayer") is None
