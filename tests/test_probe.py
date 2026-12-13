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


def test_an_ungrounded_marker_is_not_scored():
    """A guessed marker reports a verdict either way, and both lie."""
    probe = load_probe()
    said, body = probe.verdict(PAY_ONLY)
    bucket, _, _, _ = probe.classify(said, None, EXCERPTS, body)
    assert bucket == "unscored"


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


def test_every_question_is_scored_or_says_why_not():
    probe = load_probe()
    for q in probe.QUESTIONS:
        assert q.get("marker") or q.get("unknown"), q["q"]
