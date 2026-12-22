"""The pay stub checker.

The thing this module can get wrong is not missing a shortfall -- it is
inventing one. A member sent to their steward over a number that was always
correct does not come back, and tells people. So most of what is tested here
is restraint: that a correct stub is silent, that a check with missing input
says so rather than assuming, and that nothing is ever quietly skipped.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from stub_check import CardNotReviewed, audit  # noqa: E402


CARD = {
    "reviewed": True,
    "overtime": {
        "overtime": {"multiplier": 1.5, "citation": "(87) Overtime"},
        "double": {"multiplier": 2.0, "citation": "(87) Double Time"},
    },
    # Section (85): a PERCENTAGE of regular pay for the pay period, by
    # shift number. 'basis' is what the percentage is paid on, which the
    # agreement leaves unsettled -- unset until officers rule on it.
    "shift_premium": {
        "2": {"percent": 5, "basis": None,
              "citation": "(85) Shift Premium and Hours"},
        "3": {"percent": 10, "basis": None,
              "citation": "(85) Shift Premium and Hours"},
    },
}


def stub(**over):
    """A clean week on afternoons: 40 straight hours, premium paid."""
    base = {
        "base_rate": 32.40,
        "shift": 2,                       # second shift, by start time
        "seven_day_operation": False,
        "lines": [
            {"kind": "straight", "hours": 40, "rate": 32.40, "amount": 1296.00},
            {"kind": "shift_premium", "hours": 40, "rate": 0.65,
             "amount": 26.00},
        ],
    }
    base.update(over)
    return base


def test_a_correct_stub_says_nothing():
    """The most important test in the file.

    Every other check in this module is worth less than nothing if a week
    that was paid properly comes back with a finding on it.
    """
    report = audit(stub(), CARD)
    assert report.findings == [], report.findings
    assert report.short_by == 0


def test_an_unreviewed_rate_card_is_refused_outright():
    """Not used with a warning. A warning on a screen is not a review."""
    card = dict(CARD)
    card["reviewed"] = False
    with pytest.raises(CardNotReviewed):
        audit(stub(), card)


def test_a_line_that_does_not_multiply_out_is_caught():
    """Needs no contract at all, so it cannot be wrong about the agreement."""
    s = stub()
    s["lines"][0]["amount"] = 1269.00          # two digits transposed
    report = audit(s, CARD)
    assert len(report.findings) == 1
    found = report.findings[0]
    assert found.check == "line arithmetic"
    assert found.expected == 1296.00
    assert found.difference == 27.00
    assert found.citation == ""                 # no clause needed to say this


def test_overtime_paid_at_straight_time_is_caught_with_its_clause():
    s = stub()
    s["lines"].append({"kind": "overtime", "hours": 8, "rate": 32.40,
                       "amount": 259.20})
    report = audit(s, CARD)
    rate = [f for f in report.findings if f.check == "overtime rate"]
    assert len(rate) == 1
    assert rate[0].expected == 388.80           # 8 hours at 48.60
    assert rate[0].actual == 259.20
    assert rate[0].citation == "(87) Overtime"


def test_a_missing_shift_premium_is_a_finding_not_a_shrug():
    s = stub()
    s["lines"] = [ln for ln in s["lines"] if ln["kind"] != "shift_premium"]
    report = audit(s, CARD)
    missing = [f for f in report.findings if f.check == "shift premium"]
    assert len(missing) == 1
    assert "5%" in missing[0].says
    assert missing[0].citation == "(85) Shift Premium and Hours"


def test_the_premium_amount_is_not_checked_while_its_base_is_unsettled():
    """Section (85) pays a percentage of "regular pay for the pay period",
    and whether that includes overtime pay is not settled by the text.
    Section (90) says the premium stacks with overtime, which tells us it
    applies -- not what it applies to. The amount goes unchecked, aloud."""
    report = audit(stub(), CARD)
    assert "shift premium is present" in report.checked
    skips = [k for k in report.skipped if k.check == "shift premium amount"]
    assert len(skips) == 1
    assert "officers" in skips[0].why


def test_first_shift_is_not_told_it_can_never_earn_a_premium():
    """Letter (73) pays first shift a premium for an early start, so
    "first shift earns none" was a false all-clear."""
    report = audit(stub(shift=1), CARD)
    assert not [f for f in report.findings if f.check == "shift premium"]
    assert not any("premium" in c for c in report.checked)
    skips = [k for k in report.skipped if k.check == "shift premium"]
    assert len(skips) == 1 and "(73)" in skips[0].why


def test_an_unknown_seven_day_operation_stops_the_overtime_check():
    """Section (88) replaces the overtime rules for seven-day operations:
    Sunday is time and a quarter rather than double, and double time falls
    on the seventh consecutive day. Not knowing which set of rules applies
    makes every overtime finding a coin flip."""
    s = stub(seven_day_operation=None)
    s["lines"].append({"kind": "overtime", "hours": 8, "rate": 32.40,
                       "amount": 259.20})
    report = audit(s, CARD)
    assert not [f for f in report.findings if f.check == "overtime rate"]
    skips = [k for k in report.skipped if k.check == "overtime rate"]
    assert len(skips) == 1
    assert "(88)" in skips[0].why


def test_a_seven_day_worker_is_not_checked_against_the_wrong_rates():
    s = stub(seven_day_operation=True)
    s["lines"].append({"kind": "overtime", "hours": 8, "rate": 32.40,
                       "amount": 259.20})
    report = audit(s, CARD)
    assert not [f for f in report.findings if f.check == "overtime rate"]
    assert [k for k in report.skipped if k.check == "overtime rate"]


def test_without_a_base_rate_the_overtime_check_refuses_to_guess():
    """It could infer a base rate from the straight-time line. It must not:
    a guessed base makes every finding underneath it worthless."""
    s = stub(base_rate=None)
    s["lines"].append({"kind": "overtime", "hours": 8, "rate": 32.40,
                       "amount": 259.20})
    report = audit(s, CARD)
    assert not [f for f in report.findings if f.check == "overtime rate"]
    skips = [k for k in report.skipped if k.check == "overtime rate"]
    assert len(skips) == 1
    assert "base hourly rate" in skips[0].why


def test_a_correctly_paid_overtime_line_stays_silent():
    """The premium/overtime interaction used to be skipped here on the
    theory that it varies by agreement. Section (90) settled half of it --
    shift premium is explicitly excluded from anti-pyramiding, so it does
    stack. What stays unsettled is the base the percentage applies to,
    which is now its own skip. This test holds the other half: a correct
    overtime line must not produce a finding."""
    s = stub()
    s["lines"].append({"kind": "overtime", "hours": 8, "rate": 48.60,
                       "amount": 388.80})
    report = audit(s, CARD)
    assert report.findings == [], report.findings
    assert any("premium-rate line" in c for c in report.checked)


def test_an_unknown_shift_is_skipped_rather_than_assumed_to_be_first():
    report = audit(stub(shift=None), CARD)
    skips = [k for k in report.skipped if k.check == "shift premium"]
    assert len(skips) == 1
    assert skips[0].needs


def test_every_check_either_runs_or_says_why_not():
    """The rule the module exists for.

    An empty stub should produce a report in which every single check is
    accounted for. A check that can go quiet without appearing in any of
    the three lists is a check that can fail silently, and silence here
    reads to a member as 'your pay is fine'.
    """
    import stub_check

    report = audit({"lines": []}, CARD)
    named = {f.check for f in report.findings} \
        | {k.check.split(" on ")[0] for k in report.skipped} \
        | {c.split(" on ")[0] for c in report.checked}
    for check in stub_check.CHECKS:
        label = check.__name__.replace("check_", "").replace("_", " ")
        label = {"line math": "line arithmetic",
                 "overtime rate": "overtime rate",
                 "shift premium": "shift premium"}[label]
        assert label in named, f"{check.__name__} went quiet: {report}"


def test_the_total_is_not_called_what_the_member_is_owed():
    """short_by is a starting point for a steward conversation, not a
    figure to put in one. The naming is the guardrail."""
    s = stub()
    s["lines"][0]["amount"] = 1200.00
    report = audit(s, CARD)
    assert report.short_by == 96.00
    assert not hasattr(report, "owed")


def line(kind, hours, rate, amount):
    return {"kind": kind, "hours": hours, "rate": rate, "amount": amount}


def test_no_correctly_paid_rate_is_ever_called_wrong():
    """One rate that multiplies out evenly proved nothing: $32.40 passed
    while 287 of these 3,000 were reported short by a rounded half cent.
    Both roundings are tried, because payroll may use either."""
    for cents in range(2000, 5000):
        for ot in {cents * 3 // 2, -(-cents * 3 // 2)}:
            s = stub(base_rate=cents / 100)
            s["lines"].append(line("overtime", 8, ot / 100, 8 * ot / 100))
            assert audit(s, CARD).findings == [], (cents, ot)


def test_a_shortfall_of_two_cents_an_hour_is_still_caught():
    s = stub()
    s["lines"].append(line("overtime", 8, 48.58, 388.64))
    assert [f.check for f in audit(s, CARD).findings] == ["overtime rate"]


def test_forty_eight_straight_hours_is_not_an_all_clear():
    """The likeliest real underpayment there is, and this used to answer
    "no overtime lines on this stub" and move on."""
    s = stub(lines=[line("straight", 48, 32.40, 1555.20)])
    skips = [k for k in audit(s, CARD).skipped
             if k.check == "which hours are overtime"]
    assert len(skips) == 1 and "48 straight-time hours" in skips[0].why


def test_every_report_says_the_overtime_hours_were_not_checked():
    for seven in (None, True, False):
        report = audit(stub(seven_day_operation=seven), CARD)
        assert any(k.check == "which hours are overtime"
                   for k in report.skipped)


def test_an_overtime_line_with_no_rate_is_named():
    s = stub()
    s["lines"].append(line("overtime", 8, None, 259.20))
    assert any(k.check == "overtime rate" and "no hourly rate" in k.why
               for k in audit(s, CARD).skipped)


def test_a_seven_day_worker_is_checked_against_seven_day_rates():
    card = dict(CARD, seven_day_overtime={
        "sunday": {"multiplier": 1.25, "citation": "(88)"}})
    s = stub(seven_day_operation=True)
    s["lines"].append(line("sunday", 8, 40.50, 324.00))
    report = audit(s, card)
    assert report.findings == [], report.findings
    assert any("premium-rate line" in c for c in report.checked)


def test_an_overpayment_does_not_hide_a_shortfall():
    s = stub()
    s["lines"][0]["amount"] = 1196.00
    s["lines"].append(line("overtime", 8, 48.60, 488.80))
    report = audit(s, CARD)
    assert (report.short_by, report.over_by) == (100.00, 100.00)


def test_a_missing_premium_is_unpriced_rather_than_worth_nothing():
    report = audit(stub(lines=[line("straight", 40, 32.40, 1296.00)]), CARD)
    assert [f.check for f in report.unpriced] == ["shift premium"]
    assert report.short_by == 0
