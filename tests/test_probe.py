"""The probe's own measurement, checked the way it checks the bot.

probe_answers.py spent two days reporting that the vacation question
was answered. It was: fluently, with real citations, and without the
fact the member asked for. Nothing in the file could see that -- the
refusal regex because nothing was refused, the marker because \\b100\\b
matched the hours-of-pay figure in the (104) table.

An instrument that reports green on the failure it was built for is
worse than no instrument, so it gets tests.
"""
import importlib.util
import re
import sys
import types

import pytest


def load_probe():
    """probe_answers imports main, which wants credentials at import."""
    sys.modules.setdefault("main", types.SimpleNamespace(NEIGHBORS=5))
    spec = importlib.util.spec_from_file_location(
        "probe_answers", str(__import__("pathlib").Path(__file__).parent.parent
                             / "probe_answers.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


DISCLAIMER = ("\n_Unofficial -- verify with your committeeperson or the "
              "contract itself._")

# The answer the live site gave on 12 December, abbreviated. Every figure
# in it is real and correctly cited. It is still not what was asked.
PAY_ONLY = (
    "With 12 years of seniority, the excerpts show the basic payment in lieu "
    "of vacation with pay is 100 hours. The table places you in the 10 but "
    "less than 15 years row." + DISCLAIMER)

EXCERPTS = (
    "| 10 but less than 15 years | 100 hours | 40 hours |\n"
    "vacation leave will not exceed the number of hours represented by the "
    "employee's vacation payment rounded out to periods of full weeks.")


def vacation_marker(probe):
    return next(q for q in probe.QUESTIONS
                if "vacation" in q["q"])["marker"]


@pytest.mark.parametrize("name,answer,context,want", [
    ("pay figure only, conversion rule present", PAY_ONLY, EXCERPTS, "thin"),
    ("converts to time off",
     PAY_ONLY.replace(DISCLAIMER, "") + " Your leave is those hours rounded "
     "out to full weeks." + DISCLAIMER, EXCERPTS, "answered"),
    ("declines", "I can't tell from these excerpts." + DISCLAIMER,
     EXCERPTS, "refused"),
    ("fact never retrieved", PAY_ONLY,
     "| 10 but less than 15 years | 100 hours |", "answered"),
])
def test_the_four_outcomes(name, answer, context, want):
    probe = load_probe()
    said, body = probe.verdict(answer)
    bucket, _, _, _ = probe.classify(
        said, vacation_marker(probe), context, body)
    assert bucket == want, name


def test_a_refusal_still_reports_whether_the_fact_was_in_hand():
    """The single thing this file exists to detect.

    classify() used to return early on a refusal without computing
    it, and the caller printed the resulting None as "not in the
    excerpts" -- so a refusal with the answer sitting in front of it
    read as the contract being silent.
    """
    probe = load_probe()
    # Careful: the refusal sentence must not itself contain the marker.
    said, body = probe.verdict(
        "The excerpts do not give that figure." + DISCLAIMER)
    bucket, _, present, in_answer = probe.classify(
        said, vacation_marker(probe), EXCERPTS, body)
    assert bucket == "refused"
    assert present is True, "the rule is in EXCERPTS and must be reported"
    assert in_answer is False


def test_an_ungrounded_marker_is_not_scored():
    """A guessed marker reports a verdict either way, and both lie."""
    probe = load_probe()
    said, body = probe.verdict(PAY_ONLY)
    bucket, _, _, _ = probe.classify(said, None, EXCERPTS, body)
    assert bucket == "unscored"


REFUSED_DAYS_OFF = """From the excerpts I have, I can't tell you your \
personal days off. The contract excerpts list some vacation, holiday, \
bereavement, PAA, and work-schedule rules, but they do not give enough \
facts about your status or your current balances to say what days off are \
available to you. (National Agreement, LEAVE OF ABSENCE, p. 79)

_Unofficial — verify with your committeeperson or the contract itself._"""


def test_pointing_at_the_committeeperson_is_not_a_refusal():
    """Rule 5 changed what that phrase means, on 16 December.

    REFUSAL used to carry "check with your committeeperson", which was
    safe while the phrase lived only in rule 5's refusal template. Rule
    5 now tells the bot to close a good answer by naming where the
    deciding fact lives -- pay stub, seniority list, committeeperson --
    so the phrase belongs to correct answers too, and the three BARE
    questions are scored on refusal alone. Left in, the fix to rule 5
    would have shown up in the probe as the regression it is not.
    """
    probe = load_probe()
    cases = [
        ("a good answer that points at the committeeperson",
         "At 5 but less than 10 years it is 80 hours of vacation and 40 "
         "of PAA. Which row is yours depends on your seniority on May 1 "
         "-- check with your committeeperson or your pay stub.", False),
        ("rule 5 refusal, the subject is covered",
         "I couldn't find that in the contract excerpts I have. Check "
         "with your committeeperson.", True),
        ("rule 5 refusal, the book is not loaded",
         "That would be in the Pension Agreement, which this site has "
         "not been given yet.", True),
        ("the 16 December refusal itself",
         "From the excerpts I have, I can't tell you your personal days "
         "off.", True),
    ]
    for label, answer, want in cases:
        said, _ = probe.verdict(answer + DISCLAIMER)
        assert said.startswith("REFUSED") is want, label


def test_a_refusal_is_a_refusal_even_with_no_marker():
    """The live answer to "what days off do i have available?", 16 Dec.

    The bare questions carry no marker because the whole schedule is
    the answer. Before this, no marker meant "answered (not scored)",
    so the one outcome those questions exist to catch would have been
    recorded as a pass.
    """
    probe = load_probe()
    said, body = probe.verdict(REFUSED_DAYS_OFF)
    bucket, note, _, _ = probe.classify(said, None, EXCERPTS, body)
    assert bucket == "refused", f"scored {bucket}: {note}"


def test_the_old_vacation_marker_would_still_be_wrong():
    """Pins the bug itself, not just the fix.

    If someone widens this marker again, this is the test that says
    what widening it costs.
    """
    probe = load_probe()
    said, body = probe.verdict(PAY_ONLY)
    old, _, _, _ = probe.classify(
        said, r"\b100\b|\b2\.5\b|\bweeks\b", EXCERPTS, body)
    new, _, _, _ = probe.classify(
        said, vacation_marker(probe), EXCERPTS, body)
    assert old == "answered" and new == "thin"


def test_no_marker_matches_a_word_from_its_own_question():
    """Four of the original ten did.

    "seniority", "department", "premium", "pay" were all markers, and
    all of them appear in the question that asks about them, so the bot
    could score green by repeating the question back.
    """
    probe = load_probe()
    loose = [q["q"] for q in probe.QUESTIONS
             if q.get("marker") and re.search(q["marker"], q["q"], re.I)]
    assert not loose, loose


# Copied out of the section dumps, in the agreement's own words. The
# contract spells a number then repeats it in parentheses, and markers
# written without that would score a verbatim quotation as a failure.
CONTRACT_WORDING = [
    ("another department", "Employees laid off in a department shall, within "
     "two (2) weeks, displace employees with lesser seniority in other "
     "departments of a division."),
    ("for a parent", "five (5) days in the case of the death of an "
     "employee's current spouse, parent, child or stepchild"),
    ("probationary", "a probationary employee until ninety (90) days worked"),
    ("PAA do I get", "| 5 but less than 10 years | 80 hours | 40 hours |"),
    ("transfer to a", "shall file a written application with the Labor "
     "Relations office"),
    # (81)(d). The bot answered this one almost verbatim and an earlier
    # marker scored it THIN.
    ("bereavement day", "Payment shall be made at the employee's "
     "straight-time hourly rate on the last day worked exclusive of "
     "overtime premiums but including applicable shift and seven-day "
     "operations premium."),
    # (82), where the OCR dropped the hyphen. A marker that assumed one
    # would miss the contract's own words.
    ("jury duty", "shall be paid an amount equal to the employee's "
     "straighttime hourly rate, including applicable shift premium but "
     "exclusive of overtime, ... less the daily jury duty fee"),
]


@pytest.mark.parametrize("key,wording", CONTRACT_WORDING)
def test_markers_match_the_contracts_own_wording(key, wording):
    probe = load_probe()
    q = next(x for x in probe.QUESTIONS if key in x["q"])
    assert re.search(q["marker"], wording, re.I), q["q"]


@pytest.mark.parametrize("key,wording", [
    ("another department", "within 2 weeks"),
    ("for a parent", "five days"),
    ("probationary", "90 calendar days"),
    ("bereavement day", "your straight time hourly rate"),
    ("jury duty", "paid at your straight-time hourly rate"),
])
def test_markers_match_plain_wording_too(key, wording):
    """The bot does not always quote; it often paraphrases."""
    probe = load_probe()
    q = next(x for x in probe.QUESTIONS if key in x["q"])
    assert re.search(q["marker"], wording, re.I), q["q"]


# Verbatim from the 13 December run, where both were scored THIN. Both
# are correct answers; the markers were wrong, on the control.
REAL_ANSWERS = [
    ("shift premium", "If you mean the second shift, the premium is five "
     "percent above regular pay for the pay period. If you mean the third "
     "shift, the premium is ten percent above regular pay."),
    ("jury duty", "Yes. If you have seniority and you are called to and "
     "report for jury duty, you are paid for the work days you spend on "
     "jury duty, less the daily jury duty fee the court pays you."),
    ("for a parent", "You get 5 bereavement days for a parent. That "
     "applies when the death is of your current spouse, parent, child, "
     "or stepchild."),
    # Three runs, three verbs for the same offset.
    ("jury duty", "you are paid for the work days you spend on jury duty, "
     "but the court's daily jury duty fee is deducted"),
    ("jury duty", "you get paid for the workdays you miss, but the court's "
     "daily jury duty fee is subtracted from that pay."),
]


@pytest.mark.parametrize("key,answer", REAL_ANSWERS)
def test_markers_accept_answers_that_were_wrongly_scored_thin(key, answer):
    probe = load_probe()
    q = next(x for x in probe.QUESTIONS if key in x["q"])
    assert re.search(q["marker"], answer, re.I), q["q"]


@pytest.mark.parametrize("key,wording", [
    ("shift premium", "5% above regular pay"),
    ("shift premium", "a five (5) percent premium"),
    ("jury duty", "paid at your straight-time hourly rate"),
])
def test_markers_accept_the_other_phrasings_too(key, wording):
    probe = load_probe()
    q = next(x for x in probe.QUESTIONS if key in x["q"])
    assert re.search(q["marker"], wording, re.I), q["q"]


def test_every_question_is_scored_or_says_why_not():
    probe = load_probe()
    for q in probe.QUESTIONS:
        assert q.get("marker") or q.get("unknown"), q["q"]


def test_an_answer_that_delivers_the_fact_is_not_a_refusal():
    """A partial hedge on an answer that gives the figure.

    "the premium is 5% above regular pay ... the contract does not
    give a figure for X" was scored REFUSED while the same output
    line said the fact was in the answer.
    """
    probe = load_probe()
    answer = ("If by afternoons you mean the second shift, the premium is "
              "5% above regular pay. The contract does not give a separate "
              "figure for a rotating schedule." + DISCLAIMER)
    marker = next(q for q in probe.QUESTIONS
                  if "shift premium" in q["q"])["marker"]
    said, body = probe.verdict(answer)
    assert said.startswith("REFUSED"), "the hedge should still be detected"
    bucket, _, _, in_answer = probe.classify(said, marker, "5%", body)
    assert in_answer is True
    assert bucket == "answered", "the member got the figure"


def test_where_in_answer_finds_a_buried_fact():
    """The complaint that prompted this: a good answer, read late.

    "It wasn't until the second or third paragraph that I came across
    an easy to read digestible table that answers my question."
    """
    probe = load_probe()
    marker = vacation_marker(probe)

    buried = ("Your vacation entitlement depends on your seniority on May 1 "
              "of the vacation eligibility year.\n\n"
              "It also depends on how many pay periods you worked.\n\n"
              "Your leave is rounded out to full weeks.")
    assert probe.where_in_answer(marker, buried) == (3, 3)

    up_front = ("Your leave is rounded out to full weeks.\n\n"
                "That depends on your seniority on May 1.")
    assert probe.where_in_answer(marker, up_front) == (1, 2)

    assert probe.where_in_answer(marker, "nothing relevant here") == (None, 1)


# ---------------------------------------------------------------------
# probe_phrasing.py -- the instrument for "every time"
#
# Built on 17 December after three askings of one question produced
# three different answers. It does not carry any contract figure: the
# standard is derived from the excerpts on each run, because the only
# figures available to write into a probe file are remembered ones, and
# a remembered figure put "61%" into a marker on 16 December and sent
# the day down a hole.
#
# So what has to be tested is the derivation. Each of the three ways an
# answer can fall short gets a test that fails when the detector stops
# detecting it.
# ---------------------------------------------------------------------

def load_phrasing():
    """Unlike probe_answers, this one needs the real main's helpers."""
    from harness import load_main
    real = load_main()
    sys.modules["main"] = real
    spec = importlib.util.spec_from_file_location(
        "probe_phrasing", str(__import__("pathlib").Path(__file__).parent
                              .parent / "probe_phrasing.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, real


HOURS_TABLE = (
    "| Seniority | Hours | Pay |\n"
    "| --- | --- | --- |\n"
    "| 10 but less than 15 years | 100 | 40 |\n"
    "| 20 years or more | 160 | 40 |\n")


def chunk(number, text, title="A Section"):
    return {"id": f"c{number}", "source": "National Agreement",
            "citation": f"National Agreement > {title} > ({number})",
            "text": text}


def test_a_complete_answer_scores_ok():
    probe, _ = load_phrasing()
    chunks = [chunk("79", "Vacation is the hours rounded to weeks."),
              chunk("95", "The holidays are listed."),
              chunk("104", HOURS_TABLE)]
    answer = ("Vacation (79). Holidays (95). The schedule (104):\n\n"
              + HOURS_TABLE)
    for number in ("79", "95", "104"):
        mine = [c for c in chunks if f"({number})" in c["citation"]]
        rows = [r for c in mine for r in probe.rows_of(c)]
        carried = [r for r in rows if r in probe.rows_in(answer)]
        state = probe.state_of({"reached": bool(mine),
                                "cited": probe.cites(answer, number),
                                "rows": len(rows), "carried": len(carried)})
        assert state == "ok", f"({number}) scored {state}"


def test_a_summarised_table_is_caught_as_thin():
    """The 16 December failure: cited, fluent, six rows short."""
    probe, _ = load_phrasing()
    c = chunk("104", HOURS_TABLE)
    answer = ("With 20 years you get 160 hours (104)." )   # no table at all
    rows = probe.rows_of(c)
    carried = [r for r in rows if r in probe.rows_in(answer)]
    assert rows, "the fixture has no table rows to lose"
    state = probe.state_of({"reached": True, "cited": True,
                            "rows": len(rows), "carried": len(carried)})
    assert state == "THIN", f"a flattened table scored {state}"


def test_a_section_in_context_but_absent_from_the_answer_is_dropped():
    probe, _ = load_phrasing()
    state = probe.state_of({"reached": True, "cited": False,
                            "rows": 0, "carried": 0})
    assert state == "DROPPED"


def test_a_section_that_never_reached_context_is_lost():
    probe, _ = load_phrasing()
    state = probe.state_of({"reached": False, "cited": False,
                            "rows": 0, "carried": 0})
    assert state == "LOST"


def test_a_bare_number_is_not_a_citation():
    """104 could be a dollar figure, a page, or hours. Only (104) counts."""
    probe, _ = load_phrasing()
    assert not probe.cites("You are owed 104 dollars.", "104")
    assert not probe.cites("See page 104 of the book.", "104")
    assert probe.cites("The schedule (104) says so.", "104")
    assert probe.cites("Section 104 says so.", "104")


def test_partial_row_carriage_is_thin_not_ok():
    """Half the bands is the answer that looks right and is not."""
    probe, _ = load_phrasing()
    c = chunk("104", HOURS_TABLE)
    half = ("| Seniority | Hours | Pay |\n| --- | --- | --- |\n"
            "| 20 years or more | 160 | 40 |\n")
    rows = probe.rows_of(c)
    carried = [r for r in rows if r in probe.rows_in(f"(104)\n\n{half}")]
    assert 0 < len(carried) < len(rows), "fixture should drop some rows"
    assert probe.state_of({"reached": True, "cited": True,
                           "rows": len(rows),
                           "carried": len(carried)}) == "THIN"


def test_every_wanted_section_is_one_the_floor_guarantees():
    """If the two lists drift apart the probe measures the wrong thing.

    WANTED is what a member means by "days off". ANSWER_FLOORS is what
    retrieval promises to put in context. A section in WANTED and not in
    the floor would report LOST forever through no fault of the answer.
    """
    probe, real = load_phrasing()
    floored = {number for _pattern, keys in real.ANSWER_FLOORS
               for _source, number in keys}
    missing = [n for n, _t in probe.WANTED if n not in floored]
    assert not missing, f"WANTED sections with no floor: {missing}"


def test_the_whole_report_runs_without_touching_the_api(capsys):
    """The report prints after every paid call. A crash there wastes the run.

    30 questions at the live price is not the moment to discover a
    format string is wrong, so the whole of main_() is exercised here
    against a stub: one complete answer, one thin one, one that loses a
    section entirely, so every branch of the summary prints.
    """
    probe, real = load_phrasing()

    chunks = [chunk("79", "Vacation is the hours rounded to weeks."),
              chunk("95", "The holidays are listed."),
              chunk("104", HOURS_TABLE)]
    answers = [
        "Vacation (79). Holidays (95). Schedule (104):\n\n" + HOURS_TABLE,
        "With 20 years you get 160 hours (104). Vacation (79). (95).",
        "Vacation (79) only.",
    ]
    state = {"n": 0}

    def fake_generate(_q, _chunks, **_kw):
        answer = answers[state["n"] % len(answers)]
        state["n"] += 1
        return answer

    was = (real.retrieve, real.follow_references, real.generate_answer,
           real.available_books)
    real.retrieve = lambda *a, **k: list(chunks)
    real.follow_references = lambda c: c
    real.generate_answer = fake_generate
    real.available_books = lambda _plant: ["National Agreement"]
    try:
        code = probe.main_(["--runs", "1"])
    finally:
        (real.retrieve, real.follow_references, real.generate_answer,
         real.available_books) = was

    out = capsys.readouterr().out
    assert "complete" in out
    # The mix above cannot be complete every time, so the probe must
    # say so and exit non-zero -- that is what makes it usable in a
    # script rather than something a human has to read.
    assert "NOT complete every time" in out
    assert code == 1
    assert "THIN" in out and "DROPPED" in out, out[-600:]


def test_rows_without_a_citation_are_uncited_not_dropped():
    """The two halves of DROPPED need different fixes.

    Rows absent means the member lost the content. Rows present with no
    citation means they got the figures and cannot see where they came
    from. Reporting both as DROPPED sent the 17 December read toward
    "the prompt is skipping sections" when some of it was only a
    missing citation.
    """
    probe, _ = load_phrasing()
    lost = {"reached": True, "cited": False, "rows": 4, "carried": 0}
    uncited = {"reached": True, "cited": False, "rows": 4, "carried": 4}
    assert probe.label(lost) == "DROPPED"
    assert probe.label(uncited) == "UNCITED"
    # state_of is the core classifier and stays as it was: both are
    # failures, and neither is ok.
    assert probe.state_of(lost) == "DROPPED"
    assert probe.state_of(uncited) == "DROPPED"


def test_the_summary_and_the_run_lines_use_the_same_classifier(capsys):
    """They disagreed once: run lines said UNCITED, the summary DROPPED."""
    probe, real = load_phrasing()
    chunks = [chunk("79", "Vacation text."),
              chunk("95", "Holidays listed."),
              chunk("104", HOURS_TABLE)]
    # rows carried, citation missing
    answer = "Vacation (79). Holidays (95). The schedule:\n\n" + HOURS_TABLE
    was = (real.retrieve, real.follow_references, real.generate_answer,
           real.available_books)
    real.retrieve = lambda *a, **k: list(chunks)
    real.follow_references = lambda c: c
    real.generate_answer = lambda *a, **k: answer
    real.available_books = lambda _p: ["National Agreement"]
    try:
        probe.main_(["--runs", "1", "--only", "time off"])
    finally:
        (real.retrieve, real.follow_references, real.generate_answer,
         real.available_books) = was
    out = capsys.readouterr().out
    assert "UNCITED" in out
    assert "x DROPPED" not in out, "summary still calls an UNCITED run DROPPED"


def test_every_checking_tool_asks_as_a_plant_the_site_knows():
    """show_context.py said "plants.sterling-heights", which matches nothing,
    so ./check context left the local agreement out without a word."""
    import re
    from pathlib import Path
    from harness import load_main
    known = set(load_main().LOCAL_AGREEMENTS)
    root = Path(__file__).resolve().parent.parent
    for tool in ("eval.py", "probe_answers.py", "probe_phrasing.py",
                 "show_context.py"):
        named = re.findall(r'"([\w.-]*sterling-heights)"',
                           (root / tool).read_text())
        assert set(named) <= known, (tool, named)


def test_a_section_the_code_had_to_name_is_not_counted_as_answered():
    """Otherwise the safety net would hide what it is there to catch."""
    load_main_key()
    import probe_phrasing as p
    whole = {"reached": True, "cited": True, "rows": 0, "carried": 0}
    assert p.state_of(dict(whole, pointed=False)) == "ok"
    assert p.state_of(dict(whole, pointed=True)) == "POINTED"
    assert p.label(dict(whole, pointed=True)) == "POINTED"


def load_main_key():
    from harness import load_main
    return load_main()
