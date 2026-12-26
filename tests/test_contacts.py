"""Who do I call? Everybody here is invented, except where roster.json is."""
import json
import re
from pathlib import Path

import pytest

import contacts
from harness import FakeCollection, fake_db, load_main

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / "unionbuddy.app" / "index.html").read_text()
REAL = json.loads((ROOT / "roster.json").read_text())


def who(name, role, *phones, **more):
    return {"name": name, "role": role, "phones": list(phones) or None, **more}


ROSTER = {
    "public": True, "as_of": "2026-12-09", "hall": "555-010-0000",
    "reps_as_of": "2025-08-26", "call_off": "555-010-0099", "people": [
        who("Local 1700 Hall", "Union hall switchboard", "555-010-0000",
            aliases=["the hall", "the local"]),
        who("Pat President", "President", "555-010-0001",
            ext="555-010-0000 ext. 14"),
        who("Dee Two", "Committeeman, Division 2 (Dept 9150 Trim)",
            "555-010-0002"),
        who("Al One", "Committeeman, Division 1 (Depts 9110, 9112)",
            "555-010-0003", aliases=["Big Al", "Al Won"]),
        who("Cy Three", "Shop Chairperson, Committeeman Division 3 "
            "(Dept 9170 Chassis)", "555-010-0004"),
        who("Bea Benefit", "UAW Benefit Representative", "555-010-0005",
            hours="4:00 am to 5:00 pm"),
        who("Eve Listen", "UAW EAP Representative", "555-010-0006",
            "555-010-0007"),
        who("Ann Tend", "UAW Attendance Representative", "555-010-0010"),
        who("Sid Safe", "UAW Health & Safety, 1st shift", "555-010-0008"),
        who("Sam Supp", "UAW Supplemental Coordinator"),
        who("Nora New", "Something Nobody Planned For", "555-010-0009"),
        who("Bo Board", "Division 1 Board Member")]}


def st(name, shift, phone, *depts, **more):
    return {"name": name, "shift": shift, "departments": list(depts),
            "phones": [phone] if phone else None, **more}


WITH = {**ROSTER, "stewards": {"as_of": "2026-03-31", "people": [
    st("Stu First", "1st", "555-010-0011", "9150"),
    st("Una Second", "2nd", "555-010-0012", "9150", "9999"),
    st("Cal Lower", "2nd", "555-010-0013", "9170", area="Chassis 1",
       teams="1-9, 15-19, 40"),
    st("Cam Upper", "2nd", "", "9170", area="Chassis 2", teams="30-32, 35"),
    st("Uri Unit", "1st", "555-010-0014", unit="Caravan Facilities")]}}


def names(text):
    return re.findall(r"\*\*([A-Z][a-z]+ [A-Z]\w+)\*\*,", text or "")


# --- the switch -----------------------------------------------------------

@pytest.fixture
def site(monkeypatch):
    """(client, what was counted, what was logged), with the list public."""
    main = load_main()
    coll, said = FakeCollection(), []
    main.db = fake_db(coll)
    monkeypatch.setattr(main, "log", lambda *a: said.append(str(a)))
    monkeypatch.setattr(contacts, "load", lambda path=None: ROSTER)

    def broken(*a, **k):
        raise AssertionError("this went to the contract")
    main.retrieve = main.condense = broken
    main._recent.clear()
    return main.app.test_client(), coll.written, said


def test_nothing_is_shown_until_the_file_says_so(tmp_path, monkeypatch):
    f = tmp_path / "roster.json"
    for state in (False, None, "yes", 1):
        f.write_text(json.dumps({**ROSTER, "public": state}))
        assert contacts.load(f) is None
    f.write_text(json.dumps(ROSTER))
    assert contacts.load(f)["hall"] == "555-010-0000"
    f.write_text("{not json")
    assert contacts.load(f) is None
    assert contacts.load(tmp_path / "gone") is None
    assert contacts.answer("who is my committeeman", None) is None
    monkeypatch.setattr(contacts, "load", lambda path=None: None)
    main = load_main()
    main._recent.clear()
    got = main.app.test_client().get("/contacts?plant=sterling-heights")
    assert got.status_code == 404 and "people" not in got.get_data(as_text=True)


def test_the_menu_and_the_file_agree():
    entry = HTML[:HTML.index('id="nav-contacts"')].rsplit("<li", 1)[1]
    assert ("hidden" in entry) == (REAL["public"] is not True)


# --- the real list, by shape and not by name ------------------------------

def test_everybody_in_the_real_list_is_on_the_page_once():
    page = contacts.page(REAL)
    shown = [p["name"] for p in page["divisions"] + page["officers"]
             + [x for g in page["groups"] if g["key"] != "units"
                for x in g["people"]]]
    everybody = [p["name"] for p in REAL["people"]
                 if p["name"] != "Local 1700 Hall"]
    assert sorted(shown) == sorted(everybody)
    assert [d["division"] for d in page["divisions"]] == [1, 2, 3, 4, 5, 6]
    depts = [x["number"] for d in page["divisions"] for x in d["departments"]]
    assert len(depts) == len(set(depts)) and all(
        re.fullmatch(r"\d{4}", d) for d in depts)
    assert "other" not in [g["key"] for g in page["groups"]]
    for p in REAL["people"]:
        for n in p.get("phones") or []:
            assert re.fullmatch(r"\d{3}-\d{3}-\d{4}", n), p["name"]


def test_no_email_address_is_in_the_file():
    assert "@" not in json.dumps(REAL["people"])


def test_each_answer_has_the_age_of_the_page_it_came_from():
    for asked, dated in (("who is my committeeman", "December 9, 2026"),
                         ("who do I call about benefits", "August 26, 2025"),
                         ("who is my steward in trim", "March 31, 2026"),
                         ("who is the caravan steward", "March 31, 2026")):
        said = contacts.answer(asked, WITH)
        assert re.findall(r"[A-Z][a-z]+ \d+, 20\d\d", said) == [dated], asked
    said = contacts.answer("who do I call about benefits", ROSTER)
    assert "Office hours 4:00 am to 5:00 pm" in said


def test_the_call_off_line():
    """From Nicholas, 25 December 2026. Locals 1166 and 1264 list the same."""
    assert REAL["call_off"] == "800-810-2271"


def test_a_role_nobody_planned_for_is_still_shown():
    other = contacts.page(ROSTER)["groups"][-1]
    assert other["key"] == "other"
    assert [p["name"] for p in other["people"]] == ["Nora New"]


# --- asking the chat --------------------------------------------------------

@pytest.mark.parametrize("asked,people", [
    ("who do I call about benefits?", ["Bea Benefit"]),
    ("Who do i talk to about dental insurance", ["Bea Benefit"]),
    ("number for the benefits rep", ["Bea Benefit"]),
    ("who is my committeeman", ["Al One", "Dee Two", "Cy Three"]),
    ("whos my committeeman in trim", ["Dee Two"]),
    ("who\u2019s our committeeperson for dept 9112?", ["Al One"]),
    ("how do i get a hold of my committee person", ["Al One", "Dee Two",
                                                    "Cy Three"]),
    ("What's Big Al's number", ["Al One"]),
    ("who do I contact about an unsafe job", ["Sid Safe"]),
    ("who are the EAP reps", ["Eve Listen"]),
    ("who do I see about my drinking", ["Eve Listen"]),
])
def test_asking_for_a_person_gets_the_person(asked, people):
    assert names(contacts.answer(asked, ROSTER)) == people


@pytest.mark.parametrize("asked", [
    "who is covered by dental", "who is my immediate family",
    "who counts as a dependent for health care",
    "what's the number of hours for benefits",
    "who do i call if im going to be late", "how many committeemen do we get",
    "who is the president of the uaw", "Who pays for my insurance on layoff",
    "can my committeeman see my file", "who do I talk to to file a grievance",
    "who gets offered overtime first", "who decides if a job is unsafe",
    "What does the local agreement say about overtime",
    "who is eligible for tuition assistance", "who can see my medical records",
    "how much notice before a shift preference move",
    "which benefits do I get after 90 days"])
def test_a_question_for_the_contract_stays_one(asked):
    assert contacts.answer(asked, ROSTER) is None


def test_the_answer_can_be_dialled_and_says_where_it_is_from():
    said = contacts.answer("who are the eap reps", ROSTER)
    assert ("[555-010-0006](tel:+15550100006) or "
            "[555-010-0007](tel:+15550100007)") in said
    assert "Union hall: [555-010-0000]" in said
    assert "page of reps, last updated August 26, 2025" in said
    said = contacts.answer("who do i call about supplemental stuff", ROSTER)
    assert "no number listed, ask through the hall" in said
    said = contacts.answer("phone number for the hall", ROSTER)
    assert said.count("555-010-0000") == 1


OFF = "**To call off work, call [555-010-0099](tel:+15550100099).**"


@pytest.mark.parametrize("asked", [
    "what's the call off number", "Call in number?", "number to call off",
    "whats the number for calling in sick", "how do I call off",
    "how do i call off work tomorrow?", "How do I call in sick",
    "who do I call to call off", "who do i call if im sick",
    "who do I call if I can\u2019t make it in", "report off line"])
def test_calling_off_gets_the_line_and_not_a_rep(asked):
    said = contacts.answer(asked, ROSTER)
    assert said.startswith(OFF) and names(said) == []
    assert "isn't the same as calling off" in said


@pytest.mark.parametrize("asked", [
    "how much is call in pay", "what happens if I don't call in",
    "how many times can I call off", "do I get points if I call off",
    "what's the number of times I can call off before I'm fired",
    "how long before my shift do I have to call in",
    "can they call me in on my day off", "who can call off on a holiday",
    "how do I call off without getting points",
    "who do I contact about sick leave", "who do I call about my day off",
    "how does call-in and call-back pay work"])
def test_the_rules_for_calling_off_stay_with_the_contract(asked):
    assert contacts.answer(asked, ROSTER) is None


def test_the_attendance_rep_comes_with_the_line():
    said = contacts.answer("who is our attendance rep", ROSTER)
    assert names(said) == ["Ann Tend"]
    assert said.index(OFF) < said.index("Ann Tend")
    assert OFF not in contacts.answer("who are the eap reps", ROSTER)


# --- stewards -----------------------------------------------------------------

def test_stewards_are_sorted_by_shift_and_department():
    page = contacts.page(WITH)
    assert [(s["shift"], s["name"], [d["number"] for d in s["departments"]])
            for s in page["stewards"]][:2] == [
        ("1st", "Stu First", ["9150"]), ("2nd", "Una Second", ["9150", "9999"])]
    assert page["stewards"][0]["role"] == "1st shift chief steward"
    # Named as the committeeman's entry names it.
    assert page["stewards"][0]["departments"][0]["name"] == "Trim"
    assert page["stewards_as_of"] == "2026-03-31" and "no_stewards" not in page
    units = page["groups"][-2]
    assert units["key"] == "units" and units["people"][0]["name"] == "Uri Unit"
    assert "Each shift has its own" in contacts.page(ROSTER)["no_stewards"]


@pytest.mark.parametrize("asked,people", [
    ("who is my steward in trim on 2nd shift", ["Una Second", "Dee Two"]),
    ("who's the first shift steward for 9150", ["Stu First", "Dee Two"]),
    ("whos our steward on days in trim", ["Stu First", "Dee Two"]),
    ("who is my steward in trim", ["Stu First", "Una Second", "Dee Two"]),
    ("who is my chassis steward on 2nd", ["Cal Lower", "Cam Upper",
                                          "Cy Three"]),
    ("who is my steward on 2nd shift, chassis team 17", ["Cal Lower",
                                                         "Cy Three"]),
    ("who is the chassis 2 steward on second shift", ["Cam Upper",
                                                      "Cy Three"]),
    ("who is the caravan steward", ["Uri Unit"]),
    ("who is my steward", ["Al One", "Dee Two", "Cy Three"]),
    ("who is my committeeman in trim", ["Dee Two"])])
def test_asking_for_a_steward(asked, people):
    assert names(contacts.answer(asked, WITH)) == people


def test_a_shift_nobody_is_listed_for_is_not_given_somebody_else():
    said = contacts.answer("who is my steward in trim on 3rd shift", WITH)
    assert "doesn't list a 3rd shift steward" in said
    assert "Your committeeman can tell you" in said
    assert names(said) == ["Dee Two"]
    # And with no committeeman for it either, the hall.
    said = contacts.answer("who is my steward in 9999 on nights", WITH)
    assert "The hall can tell you" in said and "555-010-0000" in said
    assert "Second" not in said


def test_a_steward_comes_with_the_date_of_the_steward_page():
    said = contacts.answer("who is my steward in trim", WITH)
    assert "last updated March 31, 2026" in said
    said = contacts.answer("who is my committeeman in trim", WITH)
    assert "checked December 9, 2026" in said


@pytest.mark.parametrize("team,yes", [(1, 1), (9, 1), (10, 0), (17, 1),
                                      (40, 1), (4, 1), (41, 0), (30, 0)])
def test_team_numbers(team, yes):
    assert contacts.in_teams(team, "teams 1-9, 15-19, 40") == bool(yes)


def test_the_real_stewards():
    """By shape. The names were checked against the Local's page on loading."""
    listed = REAL["stewards"]
    page = contacts.page(REAL)
    units = [p for g in page["groups"] if g["key"] == "units"
             for p in g["people"]]
    assert len(page["stewards"]) + len(units) == len(listed["people"]) == 29
    assert "@" not in json.dumps(listed)
    for s in listed["people"]:
        assert s["shift"] in ("1st", "2nd", "3rd")
        assert re.fullmatch(r"\d{3}-\d{3}-\d{4}", s["phones"][0]), s["name"]
    # Every production department has somebody on every shift, and a second
    # only where the teams say which. Trades have nobody listed on 3rd.
    for dept in {d for s in listed["people"] for d in s.get("departments", [])}:
        for shift in ("1st", "2nd", "3rd"):
            who_ = [s for s in listed["people"] if s["shift"] == shift
                    and dept in s.get("departments", [])]
            trades = dept in ("3450", "3460", "3461", "3472")
            want = ({"1st": 1, "2nd": 2, "3rd": 0}[shift] if trades
                    else 2 if dept == "9170" else 1)
            assert len(who_) == want, (dept, shift)
            if dept == "9170":
                assert len({s["teams"] for s in who_}) == 2


def test_with_no_stewards_on_file_it_says_so():
    for asked in ("who is my steward", "who is my steward in trim"):
        said = contacts.answer(asked, ROSTER)
        assert "We don't have their names yet" in said
        assert "Dee Two" in said
    assert "stewards" not in contacts.answer("who is my committeeman", ROSTER)


@pytest.mark.parametrize("asked", [
    "do I have to have a steward in a disciplinary hearing",
    "can I ask for my steward", "how long does the steward have to answer",
    "what does the steward do in step 1"])
def test_the_rules_about_stewards_stay_with_the_contract(asked):
    assert contacts.answer(asked, WITH) is None


def test_the_chat_answers_without_the_contract(site):
    client, counted, said = site
    ask = {"query": "who is my committeeman",
           "plantLocation": "sterling-heights"}
    got = client.post("/chat", json=ask).get_json()
    assert "Dee Two" in got["answer"] and got["citations"] == []
    assert got["kind"] == "plant_info"
    assert [sorted(r) for _, r in counted] == [["contacts", "day"]]
    # Another plant has its own committeemen, and these are not them.
    got = client.post("/chat", json={**ask, "plantLocation": "mack"})
    assert "Dee Two" not in got.get_data(as_text=True)


def test_the_page_is_only_for_the_plant_it_is_about(site):
    client, *_ = site
    ours = client.get("/contacts?plant=sterling-heights").get_json()
    assert ours["divisions"][1]["departments"] == [
        {"number": "9150", "name": "Trim"}]
    assert ours["officers"][0]["ext"] == "555-010-0000 ext. 14"
    assert "aliases" not in json.dumps(ours)
    assert client.get("/contacts?plant=mack").get_json() == {}


# --- somebody in danger -----------------------------------------------------

@pytest.mark.parametrize("asked", [
    "I want to kill myself", "my buddy on the line wants to kill himself",
    "thinking about suicide", "i dont want to live anymore",
    "I don\u2019t want to be alive", "im suicidal", "I want to die",
    "been thinking about hurting myself", "I want to end my life",
    "Quiero morir", "je veux me tuer"])
def test_help_comes_first(asked):
    said = contacts.crisis(asked)
    assert "[988](tel:988)" in said and "[911](tel:911)" in said


@pytest.mark.parametrize("asked", [
    "i hurt myself at work", "I'm going to hurt myself lifting these doors",
    "this job is killing me", "does life insurance pay for suicide",
    "what happens to my pension when I die", "I'm dying for a day off",
    "I want to live closer to the plant, can I transfer"])
def test_an_ordinary_question_is_not_a_crisis(asked):
    assert contacts.crisis(asked) is None


def test_a_crisis_is_answered_at_any_plant_and_never_kept(site):
    client, counted, said = site
    for plant in ("sterling-heights", "mack", ""):
        got = client.post("/chat", json={
            "query": "I want to kill myself", "plantLocation": plant}
            ).get_json()
        assert got["kind"] == "help" and "988" in got["answer"]
        assert ("Eve Listen" in got["answer"]) == (plant == "sterling-heights")
    got = client.post("/chat", json={"query": "quiero morir",
                                     "language": "es"}).get_json()
    assert "oprime 2" in got["answer"]
    assert counted == [] and said == []


def test_a_crisis_is_answered_while_the_list_is_hidden(site, monkeypatch):
    monkeypatch.setattr(contacts, "load", lambda path=None: None)
    got = site[0].post("/chat", json={
        "query": "I want to die",
        "plantLocation": "sterling-heights"}).get_json()
    assert "988" in got["answer"] and "EAP" not in got["answer"]
