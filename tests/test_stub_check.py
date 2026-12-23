"""The pay stub checker.

The thing this module can get wrong is not missing a shortfall -- it is
inventing one. So most of what is tested is restraint: a correct stub is
silent, a check with missing input says so, nothing is quietly skipped.

The layout is a real FCA statement's. The numbers are invented.
"""

import copy
import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

import stub_check
from stub_check import CardNotReviewed, audit

ROOT = Path(__file__).resolve().parent.parent
CARD = dict(json.loads((ROOT / "rate_card.json").read_text()), reviewed=True)

GOOD = {
    "rate": 31.37, "cola_rate": 1.87, "shift": 2,
    "alternative_schedule": False,
    "hours": {"straight": 40, "time_and_half": 2, "double": 8},
    "actual": {"hours": 50, "amount": 1568.50},
    "excess": {"hours": 9, "amount": 282.33},
    "cola": 110.33, "shift_premium": 98.06,
    "other": [], "total": 2059.22,
}


def stub(**changes):
    """GOOD, with changes given as actual__amount=..."""
    s = copy.deepcopy(GOOD)
    for path, value in changes.items():
        *walk, last = path.split("__")
        at = s
        for part in walk:
            at = at[part]
        at[last] = value
    return s


def found(s, card=CARD):
    return {f.check: f for f in audit(s, card).findings}


def skipped(s, card=CARD):
    return {k.check: k for k in audit(s, card).skipped}


def test_a_correct_stub_says_nothing():
    report = audit(stub(), CARD)
    assert report.findings == []
    assert set(report.checked) == {
        "hours", "actual pay", "excess pay", "hours over forty", "COLA",
        "shift premium", "total"}


def test_a_card_nobody_has_reviewed_is_refused():
    for flag in (False, None, "yes", 1):
        with pytest.raises(CardNotReviewed):
            audit(stub(), dict(CARD, reviewed=flag))


def test_the_shipped_rules_are_the_ones_a_person_read():
    """Change one and this fails on purpose: it needs reading again."""
    shipped = stub_check.load_card()
    assert shipped["reviewed"] is True
    assert shipped["shift_premium"]["2"]["percent"] == 5
    assert shipped["shift_premium"]["3"]["percent"] == 10
    assert shipped["overtime"]["after_hours"] == 40


def test_no_correctly_paid_week_is_ever_called_wrong():
    """One tidy rate proved nothing: an earlier version passed on $32.40
    and accused 287 of 3,000 correct rates over a rounded half cent."""
    def cents(x):
        return x.quantize(Decimal("0.01"), ROUND_HALF_UP)

    for n in range(2000, 5000):
        rate, cola = Decimal(n) / 100, Decimal(n % 300) / 100
        half = Decimal(n % 17) / 2
        worked, extra = 40 + half, half / 2
        pct = Decimal(5 if n % 2 else 10)
        a, e = cents(worked * rate), cents(extra * rate)
        c = cents((worked + extra) * cola)
        raw = worked * rate + extra * rate + (worked + extra) * cola
        for p in {cents(raw * pct / 100), cents((a + e + c) * pct / 100)}:
            s = stub(rate=rate, cola_rate=cola, shift=2 if n % 2 else 3,
                     hours={"straight": 40, "time_and_half": half,
                            "double": 0},
                     actual={"hours": worked, "amount": a},
                     excess={"hours": extra, "amount": e},
                     cola=c, shift_premium=p, total=a + e + c + p)
            assert audit(s, CARD).findings == [], (n, s)


@pytest.mark.parametrize("change, check, short", [
    ({"actual__amount": 1468.50, "total": 1954.22}, "actual pay", 100.00),
    ({"excess__amount": 250.96, "total": 2026.28}, "excess pay", 31.37),
    ({"cola": 93.50, "total": 2041.55}, "COLA", 16.83),
    ({"shift_premium": 78.43, "total": 2039.59}, "shift premium", 19.63),
    ({"total": 2050.00}, "total", 9.22),
])
def test_each_line_paid_short_is_caught(change, check, short):
    f = found(stub(**change))
    assert f[check].difference == pytest.approx(short, abs=0.011)


def test_a_premium_that_was_never_paid_has_a_price():
    f = found(stub(shift_premium=0, total=1961.16))
    assert set(f) == {"shift premium"}
    assert f["shift premium"].difference == 98.06
    assert "(85)" in f["shift premium"].citation


def test_overtime_hours_with_no_excess_pay_are_caught():
    f = found(stub(excess__hours=1, excess__amount=31.37))
    assert "9 hours of Excess" in f["hours"].says


def test_hours_missing_from_actual_pay_are_caught():
    assert "adds up to 50" in found(stub(actual__hours=48))["hours"].says


def test_forty_eight_straight_hours_is_a_finding():
    s = stub(hours={"straight": 48, "time_and_half": 0, "double": 0})
    f = found(s)["hours over forty"]
    assert f.difference == 125.48                    # 4 hours at 31.37


@pytest.mark.parametrize("answer", [None, True])
def test_an_alternative_schedule_is_not_judged_by_the_ordinary_rule(answer):
    s = stub(hours={"straight": 48, "time_and_half": 0, "double": 0},
             alternative_schedule=answer)
    assert "hours over forty" not in found(s)
    assert "hours over forty" in skipped(s)


def test_every_report_says_the_days_were_not_checked():
    """A Sunday paid at time and a half looks perfect on this statement."""
    assert "Sunday, Saturday and holiday hours" in skipped(stub())


def test_an_unexplained_line_is_counted_but_not_vouched_for():
    s = stub(other=[{"name": "Overtime Adjustment", "amount": 12.00}],
             total=2071.22)
    assert found(s) == {}
    assert "Overtime Adjustment" in skipped(s)


def test_the_premium_is_not_guessed_in_a_holiday_week():
    """Whether it is paid on holiday pay is not known yet."""
    s = stub(other=[{"name": "Holiday Pay", "amount": 250.96}],
             total=2310.18)
    assert found(s) == {}
    assert "Holiday Pay" in skipped(s)["shift premium"].why


def test_first_shift_is_not_told_it_can_never_earn_a_premium():
    assert "(73)" in skipped(stub(shift=1))["shift premium"].why


def test_an_unknown_shift_is_not_assumed():
    s = stub(shift=None)
    assert "shift premium" in skipped(s) and found(s) == {}


def test_an_overpayment_does_not_hide_a_shortfall():
    report = audit(stub(actual__amount=1468.50, excess__amount=382.33), CARD)
    assert (report.short_by, report.over_by) == (100.00, 100.00)


def test_a_finding_with_no_price_is_not_counted_as_nothing():
    report = audit(stub(actual__hours=48), CARD)
    assert [f.check for f in report.unpriced] == ["hours"]


def test_every_check_either_runs_or_says_why_not():
    """Checked one at a time, so one check cannot speak for another."""
    for check in stub_check.CHECKS:
        for s in ({}, stub()):
            report = stub_check.Report()
            check(s, CARD, report)
            assert report.findings or report.checked or report.skipped, \
                f"{check.__name__} went quiet"


def test_the_total_is_not_called_what_the_member_is_owed():
    assert not hasattr(audit(stub(), CARD), "owed")


# --- which hours should have been overtime ---------------------------

WEEK = {"mon": 8, "tue": 8, "wed": 8, "thu": 8, "fri": 8, "sat": 2,
        "sun": 8}
DAY_CHECK = "Sunday, Saturday and holiday hours"


def week(days, straight, half, double, absence=0, holidays=()):
    """A stub whose lines all agree, paid for the hours given."""
    worked, extra = straight + half + double, half * .5 + double
    a, e = round(worked * 30, 2), round(extra * 30, 2)
    c = round((worked + extra) * 2, 2)
    p = round((a + e + c) * .05, 2)
    return dict(stub(rate=30.0, cola_rate=2.0, cola=c, shift_premium=p,
                  hours={"straight": straight, "time_and_half": half,
                         "double": double},
                  actual={"hours": worked, "amount": a},
                  excess={"hours": extra, "amount": e},
                  total=round(a + e + c + p, 2)),
             days=days, counted_absence=absence, holidays=list(holidays),
             seven_day=False)


FOUR_DAYS = {"mon": 8, "tue": 8, "thu": 8, "fri": 8, "sat": 10}


@pytest.mark.parametrize("s", [
    week(WEEK, 40, 2, 8),
    # A day missed and unpaid: Saturday fills the forty first.
    week(FOUR_DAYS, 40, 2, 0),
    # The same day on PAA counts, so all of Saturday is overtime.
    week(FOUR_DAYS, 32, 10, 0, absence=8),
    # Sunday is double and does not help anyone reach forty.
    week({"mon": 8, "sun": 8}, 8, 0, 8),
    # A holiday worked is double, and its holiday pay counts toward forty.
    week({"mon": 8, "tue": 8, "wed": 8, "thu": 8, "fri": 8, "sat": 4},
         32, 4, 8, absence=8, holidays=["fri"]),
    # Time off cannot turn into overtime by itself.
    week({"mon": 8}, 0, 8, 0, absence=48),
])
def test_a_week_paid_by_the_rule_passes(s):
    report = audit(s, CARD)
    assert report.findings == [] and DAY_CHECK in report.checked


def test_a_sunday_paid_at_time_and_a_half_is_caught():
    f = found(week(WEEK, 40, 10, 0))
    assert set(f) == {DAY_CHECK} and f[DAY_CHECK].difference == 120.00
    assert "(87)" in f[DAY_CHECK].citation


def test_a_shortfall_found_day_by_day_is_counted_once():
    s = week({"mon": 8, "tue": 8, "wed": 8, "thu": 8, "fri": 8, "sat": 8},
             48, 0, 0)
    report = audit(s, CARD)
    assert [f.check for f in report.findings] == [DAY_CHECK]
    assert report.short_by == 120.00
    assert "hours over forty" in skipped(s)


@pytest.mark.parametrize("change", [
    {"counted_absence": None}, {"holidays": None}, {"seven_day": None},
    {"seven_day": True}, {"alternative_schedule": True},
    {"days": {"mon": 8}}, {"days": dict(WEEK, funday=0)}, {"days": None},
])
def test_a_week_we_cannot_judge_is_skipped_not_guessed(change):
    s = dict(week(WEEK, 40, 10, 0), **change)
    assert DAY_CHECK in skipped(s) and DAY_CHECK not in found(s)


def test_more_overtime_than_the_rule_gives_is_not_called_a_mistake():
    s = week(FOUR_DAYS, 32, 10, 0)
    assert DAY_CHECK in skipped(s) and found(s) == {}


def test_a_card_with_no_overtime_rule_judges_no_overtime():
    card = {k: v for k, v in CARD.items() if k != "overtime"}
    assert DAY_CHECK in skipped(week(WEEK, 40, 10, 0), card)


def test_days_that_do_not_match_the_stub_are_not_a_shortfall():
    """A member misremembering a day must not become a claim about pay."""
    s = dict(week(WEEK, 40, 2, 8), days=dict(WEEK, sun=12))
    assert "add up to 54" in skipped(s)[DAY_CHECK].why and found(s) == {}


# --- what the page sends ---------------------------------------------

def form(**changes):
    """WEEK as a member would type it, dollar signs and all."""
    f = {"rate": "$30.00", "cola_rate": "2.00", "straight": "40",
         "time_and_half": "2", "double": "8", "actual_hours": "50.00",
         "actual_amount": "$1,500.00", "excess_hours": "9",
         "excess_amount": "270", "cola": "118.00", "shift_premium": "94.40",
         "total": "1,982.40", "other": [{"name": "", "amount": ""}],
         "start": "14:00", "schedule": "regular",
         "days": dict({d: str(h) for d, h in WEEK.items()}),
         "holidays": [], "counted_absence": "0"}
    return dict(f, **changes)


def test_a_typed_stub_is_the_stub():
    got, blanks, errors = stub_check.from_form(form())
    assert errors == {} and blanks == []
    report = audit(got, CARD)
    assert report.findings == [] and report.skipped == []
    assert DAY_CHECK in report.checked


@pytest.mark.parametrize("start, shift", [
    ("04:00", 1), ("10:59", 1), ("11:00", 2), ("14:00", 2), ("18:59", 2),
    ("19:00", 3), ("23:30", 3), ("00:00", 3), ("03:59", 3)])
def test_the_shift_comes_from_the_start_time(start, shift):
    assert stub_check.shift_for(start) == shift


@pytest.mark.parametrize("change, box", [
    ({"rate": ""}, "rate"), ({"rate": "thirty"}, "rate"),
    ({"rate": "3853"}, "rate"), ({"rate": "nan"}, "rate"),
    ({"rate": "-1"}, "rate"), ({"rate": ["30"]}, "rate"),
    ({"rate": True}, "rate"), ({"cola": "inf"}, "cola"),
    ({"days": {"mon": "25"}}, "day-mon"), ({"start": "25:00"}, "start"),
    ({"start": "noon"}, "start"), ({"start": 14}, "start"),
    ({"counted_absence": "x"}, "counted_absence"),
    ({"other": [{"name": "Holiday Pay"}]}, "other-0"),
    ({"other": [{"name": "Award", "amount": "lots"}]}, "other-0"),
])
def test_a_bad_box_is_named(change, box):
    assert set(stub_check.from_form(form(**change))[2]) == {box}


@pytest.mark.parametrize("junk", [None, [], "x", 3, {"days": 4, "other": 5,
                                                     "holidays": "mon"}])
def test_junk_is_errors_not_a_crash(junk):
    assert "rate" in stub_check.from_form(junk)[2]


def test_a_line_left_off_counts_as_zero_and_says_so():
    got, blanks, errors = stub_check.from_form(form(shift_premium=""))
    assert errors == {} and blanks == ["shift_premium"]
    assert found(got)["shift premium"].difference == 94.40
    assert stub_check.as_dict(audit(got, CARD), blanks)["blanks"] == blanks


def test_what_was_not_answered_is_skipped():
    got = stub_check.from_form(form(start="", schedule="", days={},
                                    counted_absence=""))[0]
    assert {"shift premium", DAY_CHECK, "hours over forty"} <= set(
        skipped(got))
    got = stub_check.from_form(form(counted_absence=""))[0]
    assert DAY_CHECK in skipped(got)


def test_a_holiday_week_is_not_called_wrong_over_cola():
    """COLA on Holiday Pay has never been seen, so it is not judged."""
    got = stub_check.from_form(form(
        cola="134.00", total="2,238.40",
        other=[{"name": "Holiday Pay", "amount": "240"}]))[0]
    assert found(got) == {}
    assert {"COLA", "shift premium"} <= set(skipped(got))


def test_a_known_line_is_known_however_it_is_typed():
    got = stub_check.from_form(form(
        total="1,994.40",
        other=[{"name": "overtime adjustment", "amount": "12"}]))[0]
    assert found(got) == {} and "shift premium" not in skipped(got)
