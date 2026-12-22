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
    line: int          # index into stub['lines'], or -1 for the whole stub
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
        if not _close(expected, amount):
            report.findings.append(Finding(
                "line arithmetic", i,
                f"{hours} hours at ${money(rate)} comes to "
                f"${expected}, but the line shows ${money(amount)}",
                expected, money(amount)))
    if ran:
        report.checked.append(f"line arithmetic on {ran} line(s)")


def check_overtime_rate(stub, card, report):
    """Hours the stub CALLS overtime should be paid at the right multiple.

    That is all this checks, and the report says so every time. Which hours
    should have been overtime at all runs on compensated hours for the
    whole week, letter (73), and is not modelled yet. So forty-eight
    straight hours, or a Sunday paid at time and a half, passes this check
    -- and a member must never read that pass as "my overtime is right".

    The base rate comes from the member, not from us. We do not hold anyone's
    classification or wage progression, and guessing at a base rate would
    make every finding below it worthless.
    """
    straight = sum(float(ln.get("hours") or 0)
                   for ln in stub.get("lines") or []
                   if ln.get("kind") == "straight")
    report.skipped.append(Skipped(
        "which hours are overtime",
        "we did not check whether the right hours were paid as overtime or "
        "double time, only the rate on hours your stub already calls that"
        + (f". This stub shows {straight:g} straight-time hours, more than "
           f"40, so that is worth asking your steward about"
           if straight > 40 else ""),
        needs="the dates you worked, and the paid time off in that week"))

    if stub.get("seven_day_operation") is None:
        report.skipped.append(Skipped(
            "overtime rate",
            "we do not know whether you work a seven-day operation. "
            "Section (88) replaces the overtime rules for those jobs -- "
            "Sunday is time and a quarter rather than double time, and "
            "double time falls on the seventh consecutive day instead",
            needs="whether your operation is classed as seven-day"))
        return
    if stub.get("seven_day_operation") is True \
            and not card.get("seven_day_overtime"):
        report.skipped.append(Skipped(
            "overtime rate",
            "you work a seven-day operation, and the Section (88) rates "
            "for those jobs are not in the rate card yet",
            needs="the Section (88) rates, read out of the agreement"))
        return

    base = stub.get("base_rate")
    # The gate above only proves the (88) rates exist. They also have to be
    # the ones used: the first version opened the gate and then checked a
    # seven-day worker against the ordinary rates anyway.
    rules = (card.get("seven_day_overtime") if stub["seven_day_operation"]
             else card.get("overtime")) or {}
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
        if not rule:
            continue
        if line.get("rate") is None:
            report.skipped.append(Skipped(
                "overtime rate", f"line {i + 1} ({kind}) gives no hourly rate",
                needs="the rate from that line of the stub"))
            continue
        ran += 1
        expected = money(float(base) * float(rule["multiplier"]))
        actual = money(line["rate"])
        if not _close(expected, actual):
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
    """The shift premium line should be there, and should be the right shape.

    This was first written assuming a cents-per-hour premium, which is the
    common shape and is NOT what this agreement says. Section (85) gives
    "five (5) percent and ten (10) percent" of regular pay for the pay
    period, to the second and third shift respectively. An hourly model
    would have produced a confident finding on every correctly paid stub.

    Two further things keep this check narrow on purpose.

    The shift a member is on is defined by when it starts, not by what
    people call it: second shift starts on or after 11:00 a.m. and before
    7:00 p.m., third on or after 7:00 p.m. and before 4:00 a.m. Somebody
    who says "afternoons" may be either side of that line, so the stub
    carries a shift NUMBER and the caller is responsible for asking the
    question that gets one.

    And what the percentage applies to is genuinely unsettled in the text.
    "Regular pay for the pay period" may or may not include overtime pay,
    and Section (90) excludes shift premium from the anti-pyramiding rule,
    so it does stack -- but stacking does not tell us the base. Until the
    local's officers rule on it, the amount is not checked at all. Only
    whether the premium is there is.
    """
    shift = stub.get("shift")
    rules = card.get("shift_premium") or {}
    lines = stub.get("lines") or []

    if shift is None:
        report.skipped.append(Skipped(
            "shift premium", "we do not know which shift you are on",
            needs="your shift start time, or first, second or third shift"))
        return

    rule = rules.get(str(shift))
    if rule is None:
        if str(shift) == "1":
            report.skipped.append(Skipped(
                "shift premium",
                "first shift has no premium of its own, but letter (73) "
                "pays one for hours before your normal start or on another "
                "shift, and we cannot see whether you worked any",
                needs="any hours you worked outside your normal shift"))
        else:
            report.skipped.append(Skipped(
                "shift premium",
                f"the rate card has no premium recorded for shift {shift}",
                needs="the premium for that shift, from the agreement"))
        return

    premium_lines = [ln for ln in lines if ln.get("kind") == "shift_premium"]

    if not premium_lines:
        report.findings.append(Finding(
            "shift premium", -1,
            f"you are on shift {shift}, which the agreement says earns "
            f"{rule['percent']}% additional compensation, but this stub "
            f"has no shift premium line at all",
            None, 0.0, rule.get("citation", "")))
        return

    report.checked.append("shift premium is present")
    if not rule.get("basis"):
        report.skipped.append(Skipped(
            "shift premium amount",
            f"the {rule['percent']}% is paid on \"regular pay for the pay "
            f"period\", and whether that includes overtime pay has not "
            f"been settled by your officers, so the amount is not checked",
            needs="a ruling on what the percentage is paid on"))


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
