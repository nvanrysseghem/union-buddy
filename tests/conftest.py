"""Put main.py back the way each test found it.

load_main() hands back the cached module, so `main.retrieve = explode`
inside a test is permanent. On 16 December one such line left retrieval
raising for every test that ran after it, and the symptom was a brand
new test failing in the suite while passing on its own -- which reads
as a bug in the new test, and cost an hour before anyone looked here.

Three more were leaking when this was written: an embed stub at two
places and a condense stub that quietly replaced the /chat path's
condense for the rest of the run. Restoring at each call site works
until someone forgets, so it is done here for every test instead.

Only the seams tests actually stub. Everything else main.py holds --
counters, caches, config -- is left alone, because a fixture that
reset those would hide real coupling rather than the accidental kind.
"""
import threading

import pytest

from harness import load_main

SEAMS = (
    "embed", "nearest", "retrieve", "condense", "generate_answer",
    "follow_references", "read_index", "restore_tables", "apply_floor",
    "db", "openai",
    # Added 19 December with the podcast work. The list is not
    # self-maintaining: a new seam that tests stub and this does not
    # name leaks exactly as before, and the symptom is the same one it
    # was written for -- a new test failing in the suite and passing
    # alone. It cost twenty minutes to rediscover.
    "load_podcast", "podcast_from_file",
)


@pytest.fixture(autouse=True)
def _restore_main_seams():
    main = load_main()
    saved = {name: getattr(main, name)
             for name in SEAMS if hasattr(main, name)}
    try:
        yield
    finally:
        for name, value in saved.items():
            setattr(main, name, value)


# --- the *_ui.py files -------------------------------------------------
# Playwright is imported inside the fixture, so ./check tests still needs
# no browser.

@pytest.fixture
def page():
    """The real site at phone size, served by the real main.py."""
    pytest.importorskip("playwright.sync_api")
    from playwright.sync_api import sync_playwright
    from werkzeug.serving import make_server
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
