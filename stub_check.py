#!/usr/bin/env python3
"""
Check a pay stub against the contract, and say nothing that cannot be shown.

    from stub_check import audit
    report = audit(stub, card)

Everything else in this project answers questions about the contract. This
applies the contract to one member's own money, which is a different kind of
claim and a more dangerous one. Telling someone they were shorted when they
were not sends them to their steward looking foolish, and they do not come
back. So the rule here is the opposite of helpful: a check that cannot be
made is REPORTED AS NOT MADE, never guessed at and never silently dropped.

Three things follow from that rule and are worth stating before the code.

A report has three lists, not one. 'findings' is what looks wrong, 'checked'
is what was examined and came out right, and 'skipped' is every check that
could not run, each with the reason. A member reading "we checked your
overtime rate and your line arithmetic; we could not check your shift
premium because you did not say which shift you work" knows exactly how
much the green tick is worth. A bare "looks fine" is a lie by omission.

Nothing here decides anything. A finding says what the contract appears to
require, what the stub appears to show, and which clause that comes from.
It does not say the member was underpaid, because that is a conclusion
about facts this code cannot see -- a correction already in flight, a
classification it does not know about, a side letter nobody has loaded.
The member takes the arithmetic to their steward. That is the whole product.

The rate card is contract-derived data, not code, and it is reviewed by a
person before it is ever used -- the same bar the podcast drafter holds its
episodes to, for the same reason. An unreviewed card is refused outright
rather than used with a warning, because a warning on a screen is not a
review and the money is real.

The stub is described the way the FCA statement prints it, learned from a
real one on 22 December. Every hour worked is in Actual Pay at the base
rate, and the extra half or whole hour that overtime earns is a separate
Excess Pay line. The first version expected "8 hours at time and a half",
a line that statement never prints.

    {"rate": 31.37, "cola_rate": 1.87, "shift": 2,
     "alternative_schedule": False,
     "hours": {"straight": 40, "time_and_half": 2, "double": 8},
     "actual": {"hours": 50, "amount": 1568.50},
     "excess": {"hours": 9, "amount": 282.33},
     "cola": 110.33, "shift_premium": 98.06,
     "other": [{"name": "Overtime Adjustment", "amount": 12.00}],
     "total": 2071.22,
     "days": {"mon": 8, "tue": 8, "wed": 8, "thu": 8, "fri": 8, "sat": 2,
              "sun": 8},
     "holidays": [], "counted_absence": 0, "seven_day": False}

The last line of that is not on the statement. The member has to say it,
and without it the overtime hours are reported as not checked.
counted_absence is hours off that count toward forty; see letter (73).

No stub is stored anywhere. audit() takes a dict, returns a report, and
keeps nothing. There is nothing here to breach, subpoena, or leak.
"""

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

# One cent is rounding, not evidence. Time and a half on an odd number of
# cents lands on a half cent -- $20.09 gives $30.135 -- and payroll may
# round that either way. The first version reported a one-cent gap, and
# called 287 of the 3,000 rates between $20 and $50 wrong when every one
# of them was paid correctly. A real underpayment is bigger than a penny.
ROUNDING = 0.01


@dataclass
class Finding:
    """One thing that does not add up, in terms the member can act on."""

    check: str
    says: str          # plain words, no verdict
    expected: float    # None when something is missing but has no price yet
    actual: float
    citation: str = ""  # "" where the check needs no contract at all

    @property
    def difference(self):
        """Dollars short (negative is over), or None if it has no price."""
        if self.expected is None:
            return None
        return round(self.expected - self.actual, 2)


@dataclass
class Skipped:
    """A check that did not run, and why. Never omitted from a report."""

    check: str
    why: str
    needs: str = ""     # what the member or the card would have to supply


@dataclass
class Report:
    findings: list = field(default_factory=list)
    checked: list = field(default_factory=list)
    skipped: list = field(default_factory=list)

    @property
    def short_by(self):
        """Total of the shortfalls, for the member's own arithmetic.

        Shortfalls only. Netting them against overpayments let a line
        $100 short and a line $100 over add up to nothing wrong. A finding
        with no price is not in here either: see unpriced, and never show
        this number without it.

        Deliberately not called 'owed'. It is the sum of what the stub
        appears to differ from the contract by, which is a starting point
        for a conversation with a steward and not a figure to put in one.
        """
        return round(sum(f.difference for f in self.findings
                         if (f.difference or 0) > 0), 2)

    @property
    def over_by(self):
        """Total of the lines that came out higher than expected."""
        return round(-sum(f.difference for f in self.findings
                          if (f.difference or 0) < 0), 2)

    @property
    def unpriced(self):
        """Findings where something is missing and we cannot say how much."""
        return [f for f in self.findings if f.difference is None]


class CardNotReviewed(Exception):
    """A rate card nobody has checked is not evidence about anyone's pay."""


def money(x):
    return round(float(x) + 0.0, 2)


def _close(a, b):
    """The same amount, allowing for a cent of payroll rounding."""
    return round(abs(float(a) - float(b)), 4) <= ROUNDING


# ---------------------------------------------------------------------
# The checks
#
# Each takes (stub, card, report). One that cannot run must say so: a check
# that returns neither a finding nor a skip has failed silently, which is
# the failure this module exists to avoid.
# ---------------------------------------------------------------------

def _need(report, check, stub, *paths):
    """The named numbers off the stub, or None and a skip saying which."""
    values, missing = [], []
    for path in paths:
        value = stub
        for part in path.split("."):
            value = (value or {}).get(part)
        if value is None:
            missing.append(path.replace(".", " ").replace("_", " "))
        else:
            values.append(float(value))
    if missing:
        report.skipped.append(Skipped(
            check, f"the stub entry is missing: {', '.join(missing)}",
            needs=", ".join(missing)))
        return None
    return values


def _compare(report, check, says, expected, actual, citation=""):
    if _close(expected, actual):
        report.checked.append(check)
    else:
        report.findings.append(Finding(
            check, f"{says} comes to ${expected:,.2f}; the stub shows "
                   f"${actual:,.2f}", money(expected), money(actual),
            citation))


def check_hours(stub, card, report):
    """The hours box should agree with the hours that were paid."""
    got = _need(report, "hours", stub, "hours.straight",
                "hours.time_and_half", "hours.double",
                "actual.hours", "excess.hours")
    if got is None:
        return
    straight, half, double, actual, excess = got
    worked, extra = straight + half + double, half * 0.5 + double
    ok = True
    if not _close(worked, actual):
        ok = False
        report.findings.append(Finding(
            "hours", f"the hours box adds up to {worked:g}, but Actual Pay "
                     f"is for {actual:g} hours", None, 0.0))
    if not _close(extra, excess):
        ok = False
        report.findings.append(Finding(
            "hours", f"{half:g} hours at time and a half and {double:g} at "
                     f"double time should make {extra:g} hours of Excess "
                     f"Pay; the stub shows {excess:g}", None, 0.0))
    if ok:
        report.checked.append("hours")


def check_base_pay(stub, card, report):
    got = _need(report, "actual pay", stub, "rate", "actual.hours",
                "actual.amount")
    if got:
        rate, hours, amount = got
        _compare(report, "actual pay", f"{hours:g} hours at ${rate:.2f}",
                 hours * rate, amount)
    got = _need(report, "excess pay", stub, "rate", "excess.hours",
                "excess.amount")
    if got:
        rate, hours, amount = got
        _compare(report, "excess pay", f"{hours:g} hours at ${rate:.2f}",
                 hours * rate, amount)


def check_over_forty(stub, card, report):
    """More than forty straight-time hours should not exist.

    Both the ordinary rule, (86), and the seven-day one, (88)(a), pay time
    and a half past forty. An Alternative Work Schedule has rules of its
    own that nobody has put in the card, so those are not judged.
    """
    check = "hours over forty"
    if stub.get("alternative_schedule") is not False:
        report.skipped.append(Skipped(
            check, "alternative schedules have their own overtime rules, and "
                   "we do not have those yet",
            needs="to know which schedule you work"))
        return
    got = _need(report, check, stub, "rate", "hours.straight")
    if got is None:
        return
    rate, straight = got
    if straight > 40 and stub.get("days"):
        report.skipped.append(Skipped(
            check, "this is part of the day by day check, so it is not "
                   "counted twice"))
    elif straight > 40:
        over = straight - 40
        report.findings.append(Finding(
            check, f"{straight:g} hours were paid at straight time. The "
                   f"agreement pays time and a half after forty, which "
                   f"would be {over * 0.5:g} more hours of Excess Pay",
            money(over * 0.5 * rate), 0.0, "(86) Time and One-Half"))
    else:
        report.checked.append(check)


DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def check_which_days(stub, card, report):
    """Were the right hours paid as overtime? Only the member can say.

    The statement prints no dates. A Sunday paid at time and a half looks
    exactly right on it, so without the hours for each day this is skipped
    and no report may read as "my overtime is correct".

    With them, (86) and (87) are one sum. The week runs Monday to Sunday.
    Sunday and holiday hours are double time and do not count toward forty.
    Everything else, plus paid time off that counts, is straight time up to
    forty and time and a half past it. The Saturday rule gives the same
    answer: it pays time and a half once forty are in, and not before.
    """
    check = "Sunday, Saturday and holiday hours"
    rule = card.get("overtime") or {}
    days = stub.get("days")
    if not days:
        report.skipped.append(Skipped(
            check, "your stub does not show which days you worked, so we "
                   "cannot tell whether any hours should have been paid at "
                   "a higher rate",
            needs="the hours you worked each day that week"))
        return
    if not rule.get("after_hours"):
        report.skipped.append(Skipped(
            check, "the rate card has no overtime rule in it",
            needs="that rule"))
        return
    if (stub.get("alternative_schedule") is not False
            or stub.get("seven_day") is not False):
        report.skipped.append(Skipped(
            check, "alternative schedules and seven-day operations have "
                   "their own overtime rules, and we do not have those yet",
            needs="to know you work a regular Monday to Friday schedule"))
        return
    if stub.get("counted_absence") is None or stub.get("holidays") is None:
        report.skipped.append(Skipped(
            check, "some paid time off counts toward your forty hours and "
                   "some time off does not",
            needs="any vacation, PAA, holiday or other paid time off that "
                  "week, and any holiday you worked"))
        return
    unknown = (set(days) | set(stub["holidays"])) - set(DAYS)
    if unknown:
        report.skipped.append(Skipped(
            check, f"we did not understand the day: "
                   f"{', '.join(sorted(unknown))}",
            needs="days as mon, tue, wed, thu, fri, sat, sun"))
        return
    got = _need(report, check, stub, "rate", "actual.hours", "excess.hours")
    if got is None:
        return
    rate, paid_for, excess = got
    worked = sum(float(h) for h in days.values())
    if not _close(worked, paid_for):
        report.skipped.append(Skipped(
            check, f"the days you gave add up to {worked:g} hours and the "
                   f"stub paid for {paid_for:g}",
            needs="the hours for each day, checked against the stub"))
        return

    double = sum(float(h) for d, h in days.items()
                 if d == "sun" or d in stub["holidays"])
    ordinary = worked - double
    over = ordinary + float(stub["counted_absence"]) - rule["after_hours"]
    half = min(ordinary, max(0.0, over))
    owed = half * 0.5 + double
    if _close(owed, excess):
        report.checked.append(check)
    elif owed > excess:
        report.findings.append(Finding(
            check, f"the days you worked come to {half:g} hours at time and "
                   f"a half and {double:g} at double time, which makes "
                   f"{owed:g} hours of Excess Pay; the stub shows "
                   f"{excess:g}", money(owed * rate), money(excess * rate),
            rule.get("citation", "")))
    else:
        # More than the rule gives means a rule or an hour we cannot see,
        # not a mistake to send anyone to payroll about.
        report.skipped.append(Skipped(
            check, f"you were paid {excess:g} hours of Excess Pay and the "
                   f"days you gave only account for {owed:g}, so something "
                   f"applies here that we do not know about",
            needs="what the extra overtime was for"))


def _unfamiliar(stub, card):
    """Lines nobody has seen COLA or the premium worked out alongside.

    A holiday week is the one that matters: if payroll pays either of them
    on Holiday Pay, checking it on worked hours alone would call a correct
    stub wrong.
    """
    known = {n.lower() for n in card.get("not_in_premium") or []}
    return [o.get("name") or "an unnamed line"
            for o in stub.get("other") or []
            if (o.get("name") or "").strip().lower() not in known]


def check_cola(stub, card, report):
    """COLA is paid on every paid hour, excess hours included.

    Learned from a real stub, not read in the agreement: COLA was paid on
    the hours worked and the excess hours added together.
    """
    if not (card.get("cola") or {}).get("on_excess_hours"):
        report.skipped.append(Skipped(
            "COLA", "the rate card does not say which hours COLA is paid on",
            needs="that rule"))
        return
    strange = _unfamiliar(stub, card)
    if strange:
        report.skipped.append(Skipped(
            "COLA", f"this stub also has {', '.join(strange)}, and we do "
                    f"not know whether COLA is paid on those hours",
            needs="a stub from a week without those lines"))
        return
    got = _need(report, "COLA", stub, "cola_rate", "actual.hours",
                "excess.hours", "cola")
    if got:
        rate, actual, excess, amount = got
        _compare(report, "COLA", f"{actual + excess:g} hours at ${rate:.2f}",
                 (actual + excess) * rate, amount)


def check_shift_premium(stub, card, report):
    """The percentage in (85), on what payroll pays it on.

    (85) says "regular pay for the pay period" and does not define it. A
    real stub shows payroll applying it to Actual Pay, Excess Pay and COLA
    together, the widest reading of the three. The card records that as
    practice, not as contract.

    The amounts used are the ones ON the stub, so a mistake in Actual Pay
    is reported once and not again here.
    """
    check = "shift premium"
    shift = stub.get("shift")
    rule = (card.get("shift_premium") or {}).get(str(shift))
    if shift is None:
        report.skipped.append(Skipped(
            check, "we do not know which shift you are on",
            needs="your shift start time"))
        return
    if rule is None:
        report.skipped.append(Skipped(
            check, "first shift has no premium of its own, but letter (73) "
                   "pays one for hours before your normal start or on "
                   "another shift, and we cannot see whether you worked any"
            if str(shift) == "1" else
            f"the rate card has no premium recorded for shift {shift}",
            needs="any hours you worked outside your normal shift"))
        return
    strange = _unfamiliar(stub, card)
    if strange:
        report.skipped.append(Skipped(
            check, f"this stub also has {', '.join(strange)}, and we do not "
                   f"know whether the premium is paid on that",
            needs="a stub from a week without those lines"))
        return
    got = _need(report, check, stub, "actual.amount", "excess.amount",
                "cola", "shift_premium")
    if got:
        *parts, amount = got
        _compare(report, check,
                 f"{rule['percent']}% of your actual pay, excess pay and "
                 f"COLA", sum(parts) * rule["percent"] / 100, amount,
                 rule.get("citation", ""))


def check_total(stub, card, report):
    got = _need(report, "total", stub, "actual.amount", "excess.amount",
                "cola", "shift_premium", "total")
    if got:
        *parts, total = got
        other = sum(float(o.get("amount") or 0)
                    for o in stub.get("other") or [])
        _compare(report, "total", "every earnings line added together",
                 sum(parts) + other, total)
    for o in stub.get("other") or []:
        report.skipped.append(Skipped(
            o.get("name", "unnamed line"),
            "we counted this in the total but cannot check the amount "
            "itself, because the stub does not say how it was worked out",
            needs="an explanation from payroll"))


CHECKS = (check_hours, check_base_pay, check_over_forty, check_which_days,
          check_cola, check_shift_premium, check_total)


def audit(stub, card):
    """Run every check against one stub and return a Report.

    Order of the lists in the report is the order the checks are declared,
    which keeps output stable for tests and for anyone reading two reports
    side by side.
    """
    if not card.get("reviewed") is True:
        raise CardNotReviewed(
            "this rate card has not been reviewed by a person; "
            "nothing will be checked against it")

    report = Report()
    for check in CHECKS:
        check(stub, card, report)
    return report


# ---------------------------------------------------------------------
# From the page
# ---------------------------------------------------------------------

def load_card(path=Path(__file__).with_name("rate_card.json")):
    return json.loads(Path(path).read_text())


def shift_for(start):
    """1, 2 or 3 from "14:00", by the start times in (85)(b)."""
    hours, minutes = str(start).split(":")[:2]
    at = int(hours) * 60 + int(minutes)
    if not (0 <= int(minutes) < 60 and 0 <= at < 24 * 60):
        raise ValueError("not a time of day")
    if 4 * 60 <= at < 11 * 60:
        return 1
    return 2 if 11 * 60 <= at < 19 * 60 else 3


SCHEDULES = {"regular": (False, False), "alternative": (True, False),
             "seven_day": (False, True)}

# Where each box on the page goes, the most it can hold, and whether the
# statement leaves the line off when there is nothing in it. A box left
# empty there means zero, and the report says so. A box left empty anywhere
# else is a number we do not have.
BOXES = {
    "rate": ("rate", 500, False),
    "cola_rate": ("cola_rate", 100, False),
    "straight": ("hours.straight", 168, False),
    "time_and_half": ("hours.time_and_half", 168, True),
    "double": ("hours.double", 168, True),
    "actual_hours": ("actual.hours", 168, False),
    "actual_amount": ("actual.amount", 99999, False),
    "excess_hours": ("excess.hours", 168, True),
    "excess_amount": ("excess.amount", 99999, True),
    "cola": ("cola", 99999, True),
    "shift_premium": ("shift_premium", 99999, True),
    "total": ("total", 99999, False),
}
MAX_OTHER = 12


def _number(raw, most, least=0.0):
    """A typed number, None if the box is empty, ValueError if neither."""
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, (str, int, float)):
        raise ValueError("That isn't a number")
    text = str(raw).replace("$", "").replace(",", "").strip()
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        raise ValueError("That isn't a number") from None
    if not math.isfinite(value):
        raise ValueError("That isn't a number")
    if value < least:
        raise ValueError("That can't be less than zero" if least == 0
                         else "That's too low")
    if value > most:
        raise ValueError("That looks too high. Check the decimal point")
    return value


def from_form(form):
    """What a member typed, as a stub. Returns (stub, blanks, errors).

    errors is {box: what is wrong with it}. blanks are the lines that were
    left empty and counted as zero, so the report can say which.
    """
    form = form if isinstance(form, dict) else {}
    stub, blanks, errors = {"hours": {}, "actual": {}, "excess": {}}, [], {}

    for box, (path, most, optional) in BOXES.items():
        try:
            value = _number(form.get(box), most)
        except ValueError as e:
            errors[box] = str(e)
            continue
        if value is None:
            if not optional:
                errors[box] = "Copy this one from your stub"
                continue
            blanks.append(box)
            value = 0.0
        *walk, last = path.split(".")
        at = stub
        for part in walk:
            at = at[part]
        at[last] = value

    stub["other"] = []
    rows = form.get("other")
    for i, row in enumerate((rows if isinstance(rows, list) else [])
                            [:MAX_OTHER]):
        row = row if isinstance(row, dict) else {}
        name = str(row.get("name") or "").strip()[:60]
        try:
            amount = _number(row.get("amount"), 99999, least=-99999)
        except ValueError as e:
            errors[f"other-{i}"] = str(e)
            continue
        if amount is None and not name:
            continue
        if amount is None:
            errors[f"other-{i}"] = "How much was this line?"
            continue
        stub["other"].append({"name": name, "amount": amount})

    stub["shift"] = None
    if form.get("start"):
        try:
            stub["shift"] = shift_for(form["start"])
        except (ValueError, TypeError):
            errors["start"] = "That isn't a time"

    stub["alternative_schedule"], stub["seven_day"] = SCHEDULES.get(
        str(form.get("schedule") or ""), (None, None))

    given = form.get("days") if isinstance(form.get("days"), dict) else {}
    days = {}
    for day in DAYS:
        try:
            value = _number(given.get(day), 24)
        except ValueError as e:
            errors[f"day-{day}"] = str(e)
            continue
        if value is not None:
            days[day] = value
    stub["days"] = days or None
    holidays = form.get("holidays")
    stub["holidays"] = [d for d in DAYS if isinstance(holidays, list)
                        and d in holidays]
    try:
        stub["counted_absence"] = _number(form.get("counted_absence"), 168)
    except ValueError as e:
        errors["counted_absence"] = str(e)
    return stub, blanks, errors


def as_dict(report, blanks=()):
    """A report the page can draw. No totals are given without unpriced."""
    return {
        "findings": [{"check": f.check, "says": f.says,
                      "difference": f.difference, "citation": f.citation}
                     for f in report.findings],
        "checked": list(report.checked),
        "skipped": [{"check": k.check, "why": k.why, "needs": k.needs}
                    for k in report.skipped],
        "short_by": report.short_by,
        "over_by": report.over_by,
        "unpriced": len(report.unpriced),
        "blanks": list(blanks),
    }
