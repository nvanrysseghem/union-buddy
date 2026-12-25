"""The daily totals, and that nothing but totals gets into them."""
import re
import types
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

import usage
from harness import FakeCollection, fake_db, load_main

SITE = Path(__file__).resolve().parent.parent / "unionbuddy.app"
HTML = (SITE / "index.html").read_text()
CHUNKS = [{"id": "a", "citation": "National Agreement > (79) Shift Change",
           "source": "National Agreement (2023)", "page": 90, "text": "words"},
          {"id": "b", "citation": "National Agreement > (12) Jury Duty",
           "source": "National Agreement (2023)", "page": 20, "text": "words"}]


@pytest.fixture
def ask(monkeypatch):
    """Ask /chat something. Returns (ask, what was written)."""
    main = load_main()
    coll = FakeCollection()
    main.db = fake_db(coll)
    main.condense = lambda q, h: (q, False)
    main.retrieve = lambda q, plant=None: CHUNKS
    main.follow_references = lambda chunks: chunks
    main.generate_answer = lambda *a, **k: "Nine days. (79) Shift Change, p. 90"
    monkeypatch.setattr(main, "available_books", lambda plant=None: [])
    monkeypatch.setattr(main, "log", lambda *a: None)

    def go(query="my secret question", headers=None, **body):
        main._recent.clear()
        return main.app.test_client().post(
            "/chat", headers=headers or {}, json={"query": query, **body})
    go.main = main
    return go, coll.written


def flat(row):
    """Every name and number written, increments as plain numbers."""
    return {k: flat(v) if isinstance(v, dict) else getattr(v, "value", v)
            for k, v in row.items()}


def test_a_question_adds_one_to_each_total(ask):
    go, written = ask
    assert go(plantLocation="Toledo", language="es").status_code == 200
    (day, row), = written
    today = datetime.now(go.main.PLANT_TZ).date().isoformat()
    assert day == today
    assert flat(row) == {
        "day": today, "questions": 1, "plants": {"toledo": 1},
        "languages": {"es": 1},
        # Only the section it cited, by name, with its book.
        "sections": {"(79) Shift Change, National Agreement": 1}}


def test_nothing_a_member_typed_is_ever_written(ask):
    go, written = ask
    go(plantLocation="John Smith C-ID 123", language="my own words",
       history=[{"role": "user", "text": "private"}])
    said = str(flat(written[0][1])).lower()
    for leak in ("secret", "smith", "123", "own words", "private", "nine"):
        assert leak not in said
    assert flat(written[0][1])["plants"] == {"other": 1}
    # A rewording hands excerpts back, and those are the browser's words.
    go.main.condense = lambda q, h: (q, True)
    go(context=[{"text": "t", "citation": "Book > (79) Injected",
                 "source": "Book", "page": 90}])
    assert "sections" not in written[1][1] and written[1][1]["questions"]


def test_the_ones_that_did_not_work_are_counted_apart(ask):
    go, written = ask
    go.main.generate_answer = lambda *a, **k: "I couldn't find that."
    go()
    go.main.retrieve = lambda q, plant=None: []
    go()

    def broken(q, plant=None):
        raise RuntimeError("no")
    go.main.retrieve = broken
    assert go().status_code == 500
    assert ["unsourced" in r for _, r in written] == [True, True, False]
    assert ["failed" in r for _, r in written] == [False, False, True]
    assert all("questions" in r for _, r in written)
    assert go("any food trucks today?").status_code == 200
    assert sorted(written[-1][1]) == ["day", "updates"]


def test_the_switch_leaves_a_browser_out(ask):
    go, written = ask
    assert go(headers={"X-Not-Counted": "1"}).status_code == 200
    assert written == []


def test_a_count_that_fails_does_not_cost_the_answer(ask):
    go, _ = ask
    go.main.db = object()
    got = go()
    assert got.status_code == 200 and "Nine days" in got.get_json()["answer"]


def test_a_member_is_not_kept_waiting_for_a_count():
    got = {}
    doc = types.SimpleNamespace(set=lambda row, **k: got.update(k))
    db = types.SimpleNamespace(collection=lambda n: types.SimpleNamespace(
        document=lambda i: doc))
    usage.add(db, date(2026, 12, 25), "questions")
    assert got == {"merge": True, "retry": None, "timeout": 3}


def test_the_plants_are_the_ones_on_the_page():
    listed = HTML.split('id="plant-selector"')[1].split("</select>")[0]
    assert set(re.findall(r'<option value="([^"]+)"', listed)) == usage.PLANTS


def run(*argv, days=None, feedback=()):
    said = []
    colls = {"usage": FakeCollection(docs=days or {}),
             "feedback": FakeCollection(docs=dict(enumerate(feedback)))}
    db = types.SimpleNamespace(collection=lambda name: colls[name])
    code = usage.main(list(argv), db, date(2026, 12, 25), said.append)
    return code, "\n".join(said)


def test_the_report_adds_the_days_up():
    def row(day, **more):
        return dict({"day": day, "questions": 2, "plants": {"toledo": 2},
                     "sections": {"(79) Shift Change, " + "B" * 60: 2}}, **more)
    days = {"a": row("2026-12-25", stubs=3), "b": row("2026-11-26"),
            "c": row("2026-11-25", questions=500),
            "d": {"day": "2026-12-01", "time_off": 4}}
    rated = [{"rating": r, "createdAt": datetime(2026, m, 25, 3,
                                                 tzinfo=timezone.utc)}
             for r, m in (("up", 12), ("up", 12), ("down", 12), ("up", 9))]
    code, said = run(days=days, feedback=rated)

    def number(label):
        return int(re.search(re.escape(label) + r"\s+(\d+)", said).group(1))
    assert code == 0 and "Nov 26 to Dec 25" in said
    assert number("Questions") == 4 and number("at least one") == 2
    assert number("Pay stubs checked") == 3 and number("time off opened") == 4
    assert number("it helped") == 2 and number("not right") == 1
    assert re.search(r"4  toledo", said) and re.search(r"4  \(79\)", said)
    assert max(map(len, said.splitlines())) <= 60
    # A week, and nothing at all.
    assert "Dec 19 to Dec 25" in run("7", days=days)[1]
    assert run()[0] == 0
    assert [run(x)[0] for x in ("0", "x", "-3")] == [2, 2, 2]


# --- the privacy page ---------------------------------------------------

def test_the_privacy_page_says_what_the_code_does():
    main = load_main()
    page = " ".join(re.sub(r"<[^>]+>", " ", HTML.split('id="privacy"')[1]
                           .split('id="room"')[0]).split())
    script = (SITE / "script.js").read_text()
    room = (SITE / "room.js").read_text()
    assert f"for {main.FEEDBACK_TTL_DAYS} days" in page
    days = re.search(r"RETENTION_DAYS = (\d+)", room).group(1)
    assert f"Posts are deleted after {days} days" in page
    chats = re.search(r"MAX_CHATS = (\d+)", script).group(1)
    assert f"up to {chats} of them" in page


def test_a_pay_stub_file_is_never_sent_anywhere():
    for name in ("stub-pdf.js", "stub.js"):
        source = (SITE / name).read_text()
        for call in re.findall(r"fetch\((.*?)\)", source, re.S):
            assert call.startswith("'/stub-check'")
        assert "FormData" not in source and "XMLHttp" not in source
        assert "UnionBuddyCount?.event" not in source
