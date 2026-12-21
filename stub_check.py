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

No stub is stored anywhere. audit() takes a dict, returns a report, and
keeps nothing. There is nothing here to breach, subpoena, or leak.
"""

from dataclasses import dataclass, field

# Pay is rounded to cents, so two amounts within half a cent are the same
# number differently rounded. Anything at or above a cent is reported --
# a penny short is still worth seeing, because the interesting thing about
# a small discrepancy is usually that it repeats every week.
TOLERANCE = 0.005
REPORTABLE = 0.01


@dataclass
class Finding:
    """One thing that does not add up, in terms the member can act on."""

    check: str
    line: int          # index into stub['lines'], or -1 for the whole stub
    says: str          # plain words, no verdict
    expected: float
    actual: float
    citation: str = ""  # "" where the check needs no contract at all

    @property
    def difference(self):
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
        """Total of the findings, for the member's own arithmetic.

        Deliberately not called 'owed'. It is the sum of what the stub
        appears to differ from the contract by, which is a starting point
        for a conversation with a steward and not a figure to put in one.
        """
        return round(sum(f.difference for f in self.findings), 2)


class CardNotReviewed(Exception):
    """A rate card nobody has checked is not evidence about anyone's pay."""


def money(x):
    return round(float(x) + 0.0, 2)


def _close(a, b):
    return abs(a - b) <= TOLERANCE


# ---------------------------------------------------------------------
# The checks
#
# Each one takes (stub, card) and appends to the report. Each is written so
# that the ONLY way it stays quiet is that it ran and found nothing: if it
# cannot run it must say so. A check that can return neither a finding nor
# a skip is a check that can fail silently, which is the failure this whole
# module exists to avoid.
# ---------------------------------------------------------------------

def check_line_math(stub, card, report):
    """Hours times rate should equal the amount on the line.

    This needs no contract at all, which makes it the one check that cannot
    be wrong about the agreement -- it can only be wrong about arithmetic,
    and arithmetic is checkable. It is also the check that catches the most
    common real error: a line keyed by hand at the plant.
    """
    lines = stub.get("lines") or []
    if not lines:
        report.skipped.append(Skipped(
            "line arithmetic", "the stub has no pay lines on it",
            needs="at least one line with hours, rate and amount"))
        return

    ran = 0
    for i, line in enumerate(lines):
        hours, rate, amount = (line.get("hours"), line.get("rate"),
                               line.get("amount"))
        if hours is None or rate is None or amount is None:
            report.skipped.append(Skipped(
                "line arithmetic",
                f"line {i + 1} ({line.get('kind', 'unlabelled')}) is "
                f"missing hours, rate or amount",
                needs="all three values from that line of the stub"))
            continue
        ran += 1
        expected = money(float(hours) * float(rate))
        if not _close(expected, float(amount)) \
                and abs(expected - float(amount)) >= REPORTABLE:
            report.findings.append(Finding(
                "line arithmetic", i,
                f"{hours} hours at ${money(rate)} comes to "
                f"${expected}, but the line shows ${money(amount)}",
                expected, money(amount)))
    if ran:
        report.checked.append(f"line arithmetic on {ran} line(s)")


def check_overtime_rate(stub, card, report):
    """Overtime hours should be paid at the contract multiple of base rate.

    The base rate comes from the member, not from us. We do not hold anyone's
    classification or wage progression, and guessing at a base rate would
    make every finding below it worthless.
    """
    base = stub.get("base_rate")
    rules = (card.get("overtime") or {})
    lines = [(i, ln) for i, ln in enumerate(stub.get("lines") or [])
             if ln.get("kind") in rules]

    if not lines:
        report.skipped.append(Skipped(
            "overtime rate", "no overtime or premium-rate lines on this stub",
            needs=""))
        return
    if base is None:
        report.skipped.append(Skipped(
            "overtime rate", "the stub does not give a base hourly rate",
            needs="your straight-time hourly rate"))
        return

    ran = 0
    for i, line in enumerate(stub.get("lines") or []):
        kind = line.get("kind")
        rule = rules.get(kind)
        if not rule or line.get("rate") is None:
            continue
        ran += 1
        expected = money(float(base) * float(rule["multiplier"]))
        actual = money(line["rate"])
        if not _close(expected, actual) \
                and abs(expected - actual) >= REPORTABLE:
            hours = float(line.get("hours") or 0)
            report.findings.append(Finding(
                "overtime rate", i,
                f"{kind.replace('_', ' ')} should be "
                f"{rule['multiplier']}x your base rate of ${money(base)}, "
                f"which is ${expected} an hour; the stub shows ${actual}",
                money(expected * hours), money(actual * hours),
                rule.get("citation", "")))
    if ran:
        report.checked.append(f"rate on {ran} premium-rate line(s)")


def check_shift_premium(stub, card, report):
    """The shift premium line should be there, and should add up.

    What this deliberately does NOT do is work out how the premium interacts
    with overtime. Whether overtime is calculated on the base rate or on the
    base plus premium varies by agreement, and getting it wrong produces a
    confident finding about a number that was always correct. Until that rule
    is read out of the book and put in the card, those hours are skipped and
    the member is told they were skipped.
    """
    shift = stub.get("shift")
    rule = (card.get("shift_premium") or {}).get(shift or "")
    lines = stub.get("lines") or []

    if not shift:
        report.skipped.append(Skipped(
            "shift premium", "you did not say which shift you work",
            needs="your shift: day, afternoon or midnight"))
        return
    if not rule:
        report.skipped.append(Skipped(
            "shift premium",
            f"the rate card has no premium recorded for the {shift} shift",
            needs="the premium for that shift, from the agreement"))
        return

    premium_lines = [(i, ln) for i, ln in enumerate(lines)
                     if ln.get("kind") == "shift_premium"]
    straight = sum(float(ln.get("hours") or 0) for ln in lines
                   if ln.get("kind") == "straight")
    other = sum(float(ln.get("hours") or 0) for ln in lines
                if ln.get("kind") not in ("straight", "shift_premium"))

    if other:
        report.skipped.append(Skipped(
            "shift premium on overtime hours",
            f"{money(other)} hour(s) were paid at a premium rate, and "
            f"whether the shift premium is added before or after overtime "
            f"is not recorded in the rate card",
            needs="that rule, read out of the agreement"))

    if not premium_lines:
        if straight:
            report.findings.append(Finding(
                "shift premium", -1,
                f"you work {shift} shift and the agreement provides a "
                f"premium of ${money(rule['per_hour'])} an hour, but this "
                f"stub has no shift premium line at all",
                money(straight * float(rule["per_hour"])), 0.0,
                rule.get("citation", "")))
        else:
            report.skipped.append(Skipped(
                "shift premium", "no straight-time hours on this stub",
                needs=""))
        return

    for i, line in premium_lines:
        if line.get("hours") is None or line.get("amount") is None:
            report.skipped.append(Skipped(
                "shift premium",
                f"line {i + 1} does not give both hours and amount",
                needs="both values from the shift premium line"))
            continue
        expected = money(float(line["hours"]) * float(rule["per_hour"]))
        actual = money(line["amount"])
        if not _close(expected, actual) \
                and abs(expected - actual) >= REPORTABLE:
            report.findings.append(Finding(
                "shift premium", i,
                f"{line['hours']} hours at the {shift} premium of "
                f"${money(rule['per_hour'])} comes to ${expected}; "
                f"the stub shows ${actual}",
                expected, actual, rule.get("citation", "")))
    report.checked.append("shift premium line")


CHECKS = (check_line_math, check_overtime_rate, check_shift_premium)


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
