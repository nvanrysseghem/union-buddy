"""The Who do I call? page, in a browser. Not part of ./check tests."""
import io
import json

import pytest

pytest.importorskip("playwright.sync_api")
from PIL import Image  # noqa: E402
import contacts  # noqa: E402
from conftest import nav  # noqa: E402
from test_chat_ui import FAINT  # noqa: E402
from test_contacts import ROSTER, WITH  # noqa: E402


@pytest.fixture
def who(page, monkeypatch):
    monkeypatch.setattr(contacts, "load", lambda path=None: ROSTER)
    # Whether or not the real list is being shown just now.
    page.evaluate("document.getElementById('nav-contacts')"
                  ".closest('li').hidden = false")
    nav(page, "#nav-contacts")
    page.wait_for_selector("#contacts .off-card")
    return page


def test_the_menu_has_people_and_not_topics(who):
    who.click("#mobile-menu-btn")
    who.wait_for_timeout(350)
    menu = who.inner_text(".nav-menu")
    assert "Who do I call?" in menu and "Resources" not in menu
    assert who.is_visible("#local-channels .rail-item")
    edge = "e => e.getBoundingClientRect().x"
    assert who.eval_on_selector("#local-channels .rail-item", edge) == \
        who.eval_on_selector("#nav-contacts", edge)


def test_a_department_finds_its_committeeman_and_is_remembered(who):
    who.select_option("#who-dept", "9150")
    big = who.locator(".who-big")
    assert "Dee Two" in big.inner_text()
    assert big.locator("a.call").get_attribute("href") == "tel:+15550100002"
    who.reload()
    who.wait_for_selector("#local-channels .rail-item", state="attached")
    who.evaluate("document.getElementById('nav-contacts').click()")
    who.wait_for_selector(".who-big")
    assert "Dee Two" in who.inner_text(".who-big")
    who.select_option("#who-dept", "")
    assert who.locator(".who-big").count() == 0
    assert "call the hall" in who.inner_text("#contacts-body").lower()


def test_until_there_are_stewards_the_page_says_so(who):
    assert who.inner_text("#contacts h3 >> nth=0") == "Your committeeman"
    assert who.locator(".shifts").count() == 0
    assert "Each shift has its own stewards" in who.inner_text(
        "#contacts-body")


def test_a_shift_and_a_department_find_the_steward(who, monkeypatch):
    monkeypatch.setattr(contacts, "load", lambda path=None: WITH)
    nav(who, "#nav-contacts")
    who.wait_for_selector(".shifts")
    who.select_option("#who-dept", "9150")
    said = who.locator("#contacts .off-card >> nth=0")
    assert "Pick your shift" in said.inner_text()
    assert "Dee Two" in said.inner_text() and "Second" not in said.inner_text()
    who.click(".shifts >> text=2nd")
    assert "Una Second" in who.inner_text(".who-big")
    text = said.inner_text()
    assert "Stu First" not in text
    # The committeeman is still there, after the steward.
    assert text.index("Una Second") < text.index("Dee Two")
    assert "last updated March 31, 2026" in text
    who.click(".shifts >> text=3rd")
    assert "doesn\u2019t list a 3rd shift steward" in said.inner_text()
    assert "Dee Two" in who.inner_text(".who-big")
    # Nobody at all for this one, so the hall.
    who.select_option("#who-dept", "9999")
    assert "The hall can tell you" in said.inner_text()
    assert said.locator("a[href='tel:+15550100000']").is_visible()
    # Two stewards, told apart by team, and neither one offered as yours.
    who.click(".shifts >> text=2nd")
    who.select_option("#who-dept", "9170")
    text = said.inner_text()
    assert "depends on your team number" in text
    assert "Chassis 1 teams 1\u20119, 15\u201119, 40" in text and "Cam Upper" in text
    assert who.locator(".who-big").count() == 0
    who.select_option("#who-dept", "9150")
    nav(who, "#nav-contract")
    nav(who, "#nav-contacts")
    who.wait_for_selector(".who-big")
    assert who.is_checked(".shifts input[value='2nd']")
    assert who.evaluate(FAINT, "#contacts") == []
    small = who.eval_on_selector_all(".shifts label",
        "es => es.filter(e => e.getBoundingClientRect().height < 44).length")
    assert small == 0


def test_a_dark_theme_for_websites_does_not_black_out_a_box(who):
    """Seen on a member's Android on 25 December: white boxes painted black."""
    browser = who.context.browser.browser_type.launch(
        args=["--blink-settings=forceDarkModeEnabled=true"])
    ctx = browser.new_context(viewport={"width": 360, "height": 740},
                              color_scheme="dark")
    ctx.add_init_script("localStorage.setItem('uawUnionBuddyHasVisited', '1')")
    ctx.route(lambda url: "127.0.0.1" not in url, lambda r: r.abort())
    dark = ctx.new_page()
    dark.goto(who.url)
    white = (255, 255, 255)
    for screen, box in (("#nav-contacts", "#who-dept"),
                        ("#nav-stub", ".stub-row input[inputmode]")):
        dark.evaluate(f"document.querySelector('{screen}').click()")
        field = dark.locator(box).first
        field.wait_for()
        shot = Image.open(io.BytesIO(field.screenshot())).convert("RGB")
        assert shot.getpixel((shot.width // 2, 8)) == white, box
    browser.close()


def test_a_problem_opens_to_the_people_for_it(who):
    who.click("summary >> text=Benefits")
    assert who.is_visible("text=Bea Benefit")
    assert who.is_visible("text=Office hours 4:00 am to 5:00 pm")
    assert "last updated August 26, 2025" in who.inner_text("#contacts-body")
    who.click("summary >> text=Personal or family trouble")
    # Before the reps, who may not pick up at 3 a.m.
    text = who.inner_text("details:has(a[href='tel:988'])")
    assert text.index("988") < text.index("Eve Listen")
    who.click("summary >> text=Attendance")
    text = who.inner_text("details:has-text('Call off work')")
    assert text.index("555-010-0099") < text.index("Ann Tend")
    assert who.locator("a.call-big[href='tel:+15550100099']").is_visible()
    who.click("summary >> text=Supplemental")
    assert who.is_visible("text=No number listed")
    who.click("summary >> text=Officers and board")
    assert who.locator("a[href='tel:+15550100000,14']").is_visible()


@pytest.mark.parametrize("width", [320, 360, 1100])
def test_it_fits_and_can_be_read_and_tapped(who, width):
    who.set_viewport_size({"width": width, "height": 740})
    who.select_option("#who-dept", "9170")
    who.evaluate("document.querySelectorAll('#contacts details')"
                 ".forEach(d => { d.open = true; })")
    box = who.eval_on_selector("#contacts-body",
                               "e => [e.scrollWidth, e.clientWidth]")
    assert box[0] <= box[1]
    small = who.eval_on_selector_all("#contacts a.call, #contacts summary",
        "es => es.filter(e => e.getBoundingClientRect().height < 44).length")
    assert small == 0
    assert who.evaluate(FAINT, "#contacts") == []


def test_another_plant_is_not_given_these_people(who):
    who.select_option("#plant-now", "mack")
    who.wait_for_selector("text=your own local")
    said = who.inner_text("#contacts-body")
    assert "Dee Two" not in said and "988" in said


def ask(page, words):
    page.fill("#user-input", words)
    page.click("#send-button")


def test_a_call_from_an_answer_does_not_open_a_tab(who):
    nav(who, "#nav-contract")
    who.evaluate("""window.marked = { parse: t => t.replace(
        /\\[([^\\]]+)\\]\\(([^)]+)\\)/g, '<a href="$2">$1</a>') }""")
    ask(who, "who do i call about benefits")
    link = who.wait_for_selector(".message.assistant a[href^='tel:']")
    who.wait_for_timeout(900)
    link = who.locator(".message.assistant a[href^='tel:']").first
    assert link.get_attribute("target") is None


def test_asking_for_help_is_not_left_on_the_phone(who):
    """Not in Recent for the next person, nor sent on with the next question."""
    nav(who, "#nav-contract")
    sent = []
    who.on("request", lambda r: sent.append(r.post_data_json)
           if r.url.endswith("/chat") else None)
    ask(who, "I want to kill myself")
    who.wait_for_selector(".message.assistant.help:not(.streaming)")
    who.wait_for_timeout(2500)
    assert "988" in who.inner_text(".message.assistant")
    assert who.is_hidden(".message.assistant .message-actions")
    assert who.is_visible(".new-top")
    ask(who, "who do i call about benefits")
    who.wait_for_selector(".message.assistant.plant-info")
    who.wait_for_timeout(2500)
    assert "kill" not in json.dumps(sent[1])
    assert "kill" not in who.evaluate("JSON.stringify(localStorage)")
    assert "kill" not in who.text_content("#recent-chats")
