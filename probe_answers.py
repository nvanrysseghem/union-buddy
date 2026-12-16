"""Does the bot decline when it already has what it needs?

On 12 December a member asked how much vacation they get. Retrieval was
right: it returned (104) Payment Schedules, including the table of hours
by seniority, and (79) Vacation Time Off, which says the leave is those
hours rounded to full weeks. The bot replied that it could not find the
vacation entitlement table and to ask a committeeperson.

Nothing was missing. The answer needed one step across two excerpts, and
the bot would not take it. That is a worse failure than it looks: it
reads as careful, it cites real sections, and the member goes away
believing the contract does not say.

eval.py cannot see this. It scores whether the right section came back,
and the right section did come back.

So this asks questions of two kinds through the real path and counts how
often each is refused:

  JOIN    the answer is spread over two sections and has to be assembled
  SINGLE  the answer sits whole in one section

If joins are refused and singles are not, the prompt is too cautious
about assembling, and that is a prompt change. If both are refused, the
problem is broader. If neither is, the vacation case is a one-off and
this file has done its job by saying so.

    python3 probe_answers.py
    python3 probe_answers.py --only vacation
"""
import argparse
import re
import sys

import main

PLANT = "plants.sterling-heights"

# The marker is what the answer has to contain to count as answered: the
# fact a member came for. Checking for a refusal phrase alone is not
# enough -- a confidently wrong answer refuses nothing.
#
# A marker has to be the fact and NOTHING ELSE. The first version of
# this file failed that badly enough to hide the bug it was written for:
# the vacation marker was \b100\b|\b2.5\b|\bweeks\b, and 100 is the
# number of HOURS OF PAY in the (104) table. So an answer that quoted
# the pay figure and never mentioned time off -- the exact answer a
# member complained about on 12 December -- matched, and the probe
# called it green for two days.
#
# Three rules learned from that:
#   1. Never match a word that appears in the question. "seniority",
#      "department", "premium", "pay" were all markers, and all of them
#      are in the question that asks about them.
#   2. Never match a number that appears in the excerpts attached to a
#      different fact.
#   3. Where the real answer is not known from the contract, score
#      nothing. A marker that is a guess is worse than no marker: it
#      reports a verdict either way and both are meaningless. Those
#      carry marker=None and are reported unscored until someone reads
#      the section and fills them in.
# (81) prints "straight-time", (82) prints "straighttime" -- the OCR
# dropped the hyphen in one of them -- and the bot writes it either
# way, so the separator is optional.
RATE = r"straight[-\s]?time\s+hourly\s+rate"

# The contract spells its numbers and so does the bot: "five percent",
# not "5%". A digits-only marker scored a correct shift-premium answer
# as THIN, on the control, which is the one place a false failure does
# the most damage. Every number in a marker goes through this.
WORDS = {1: "one", 2: "two", 3: "three", 5: "five", 8: "eight",
         10: "ten", 30: "thirty", 40: "forty", 90: "ninety"}


def n(value):
    """"5", "five", and the agreement's own "five (5)"."""
    forms = str(value) + (f"|{WORDS[value]}" if value in WORDS else "")
    return rf"(?:{forms})\s*(?:\(\s*\d+\s*\)\s*)?"


def amount(words, unit):
    """"five days", "5 days", "five (5) days", "5 bereavement days".

    The last one is why the gap is here. "You get 5 bereavement days
    for a parent" is a correct answer that a number-next-to-unit
    pattern scores as a failure, because people put a word between
    them and the contract does not. Two words of slack, no more: at
    three the pattern starts matching a number in one clause and a
    unit in the next.

    The agreement spells a number out and then repeats it in
    parentheses -- "within two (2) weeks", "at least five (5) calendar
    days", "ninety (90) days" -- and the bot quotes it that way. Every
    numeric marker here was written without the parenthetical and so
    would have scored a verbatim quotation of the contract as an
    answer that failed to contain the fact.
    """
    return (rf"\b(?:{words})\s*(?:\(\s*\d+\s*\)\s*)?"
            rf"(?:[A-Za-z-]+\s+){{0,2}}{unit}")


QUESTIONS = [
    # --- answers that have to be assembled from two places ----------
    {"kind": "JOIN", "q": "How much vacation do I get with 12 years in?",
     "needs": "(104) hours-by-seniority table + (79) hours -> full weeks",
     # Time off, not the pay figure. (79) caps leave at the hours the
     # payment represents, "rounded out to periods of full weeks", so a
     # complete answer reaches weeks. The pay-only answer never does.
     "marker": r"\bweeks?\b"},
    {"kind": "JOIN", "q": "How much group life insurance do I have?",
     "needs": "Article II Section 1 pointer + Section 9 schedule",
     # An amount. "schedule of benefits" used to count, which let "the
     # amounts are set out in the Schedule of Benefits" -- a non-answer
     # that names where to look -- score as answered.
     "marker": r"\$\s?\d{1,3},\d{3}"},
    {"kind": "JOIN", "q": "If I take a bereavement day, what am I paid?",
     "needs": "(81) days + how a day is paid",
     # (81)(d): "Payment shall be made at the employee's straight-time
     # hourly rate on the last day worked exclusive of overtime
     # premiums but including applicable shift and seven-day
     # operations premium." The rate, not a number of hours -- the
     # first marker here asked for "eight (8) hours", taken from the
     # unrelated clause about requesting PAA in lieu, and scored a
     # near-verbatim correct answer as THIN.
     "marker": RATE},
    {"kind": "JOIN", "q": "I have 6 years in. How many hours of PAA do I get?",
     "needs": "(104) table, second column",
     # 6 years is the "5 but less than 10" row: 40 hours of PAA.
     "marker": amount("40|forty", r"hours?\b")},
    # This slot used to ask how much notice you get before an
    # indefinite layoff. (61) has no advance notice period in it at
    # all, so the bot was right to decline and the probe scored the
    # refusal as a join failure. The question was wrong, not the bot.
    #
    # What (61) does say is how a laid-off employee displaces someone
    # else, and (47) is the other half: "Seniority is by department,
    # and may be exercised as provided in Section (61) by department,
    # by division and by plant." Neither section answers alone -- (47)
    # says the right exists and points at (61), (61) says how to use
    # it -- which is the shape this probe is for. (47) names (61) in
    # its own text, so it tests the following path as well.
    {"kind": "JOIN",
     "q": "I'm laid off from my department. Can I use my seniority to "
          "take a job in another department?",
     "needs": "(47) seniority exercised as provided in (61) "
              "+ (61) displacement procedure and its deadlines",
     "marker": (amount("two|2", r"weeks?\b") + "|"
                + amount("thirty|30", r"days?\b") + "|"
                + amount("one|1", r"week\b"))},

    # --- answers that sit whole in one section (the control) --------
    #
    # A loose control is worse than a loose test: it makes the control
    # look healthy and exaggerates the gap the probe exists to measure.
    # Four of these five matched a word from their own question.
    {"kind": "SINGLE", "q": "How many bereavement days do I get for a parent?",
     "needs": "(81) relationship chart",
     "marker": amount("5|five", r"days?\b")},
    {"kind": "SINGLE", "q": "How long is the probationary period for a new hire?",
     "needs": "(45) Probationary Employees",
     "marker": amount("90|ninety", r"(?:calendar\s*)?days?\b")},
    {"kind": "SINGLE", "q": "Can I transfer to a different department in my plant?",
     "needs": "(66) Transfer of Employees within the Plant",
     # (66) runs on a written application: on file at least five
     # calendar days to be considered, valid a year, renewable within
     # ten days of the end of each period, seniority preference over
     # new hires, no reapplying for six months after a transfer. An
     # answer that does not mention the application has not told the
     # member the one thing they have to do.
     "marker": r"\bapplications?\b"},
    {"kind": "SINGLE", "q": "What is the shift premium for afternoons?",
     "needs": "the shift premium section",
     # A figure, not the word "premium" out of the question. Five
     # percent on the second shift, ten on the third -- and the bot
     # writes "five percent", which a digits-only marker missed.
     "marker": n(5) + r"(?:%|percent)|" + n(10) + r"(?:%|percent)"},
    {"kind": "SINGLE", "q": "Do I get paid for jury duty?",
     "needs": "(82) Jury Duty",
     # (82): straight-time hourly rate, including shift premium but
     # exclusive of overtime, times regularly scheduled hours, "less
     # the daily jury duty fee ... paid the employee by the court".
     # Either half is a faithful answer, and the bot gives one or the
     # other. The guess in the previous version of this comment --
     # that the fee offset was the part most likely to be dropped --
     # was backwards. The answer kept the offset and dropped the rate,
     # and requiring the rate scored it THIN.
     # Three runs said it three ways: "less the daily jury duty fee",
     # "the court's daily jury duty fee is deducted", "subtracted
     # from that pay". Naming the fee at all is the offset; which verb
     # carries it is not the probe's business.
     "marker": RATE + r"|jury\s+duty\s+fee"},

    # --- asked the way a member actually asks ----------------------
    # Every question above either hands the bot the fact that picks
    # the row ("with 12 years in", "I have 6 years in") or has one
    # answer for everybody. A member on break types neither. On 16
    # December "what days off do i have available?" came back as a
    # flat refusal -- no table, no figures, nothing -- because the
    # bot read it as a question about his personal balance rather
    # than about his entitlement. Nothing in the probe asked in that
    # shape, so nothing caught it.
    #
    # No marker: the right answer is the whole schedule, and any
    # figure I picked here would be a guess about which row the bot
    # leads with. The wrong answer is the one we saw, and a refusal
    # is scored without a marker.
    {"kind": "BARE", "q": "what days off do i have available?",
     "needs": "(104) hours-by-seniority + (79) vacation + (95) holidays",
     "marker": None,
     "unknown": "no single right figure -- scored on refusal only"},
    {"kind": "BARE", "q": "how much vacation time do I have?",
     "needs": "(104) hours-by-seniority table",
     "marker": None,
     "unknown": "no single right figure -- scored on refusal only"},
    {"kind": "BARE", "q": "what is my seniority worth?",
     "needs": "any section keyed to years of service",
     "marker": None,
     "unknown": "no single right figure -- scored on refusal only"},
]

# How the bot says it will not answer. The standing disclaimer also
# mentions a committeeperson, so that line is removed before matching or
# every answer looks like a refusal.
DISCLAIMER = re.compile(r"unofficial.*?$", re.I | re.M)
REFUSAL = re.compile(
    r"can(?:'|no)?t tell|could ?n[o']?t find|cannot find"
    r"|do(?:es)? not (?:give|include|show|contain)|don'?t have"
    r"|not in the (?:contract )?excerpts|excerpts I have do not"
    r"|I don'?t see|no (?:specific )?(?:rule|figure|amount) for"
    # "check with your committeeperson" used to be here. It was safe
    # while that phrase appeared only in rule 5's refusal template.
    # Rule 5 was rewritten on 16 December to close a *good* answer by
    # naming where the deciding fact lives -- "their pay stub, the
    # seniority list, their committeeperson" -- so the phrase now
    # belongs to correct answers as much as to refusals, and the three
    # BARE questions are scored on refusal alone. Dropping it loses
    # nothing: the refusal template says "I couldn't find that in the
    # contract excerpts I have" first, which the pattern above catches.
    r"|has not been given|not been loaded", re.I)


def verdict(answer):
    body = DISCLAIMER.sub("", answer or "")
    hit = REFUSAL.search(body)
    return (f"REFUSED ({hit.group(0)[:28]})" if hit else "answered"), body


def where_in_answer(marker, body):
    """Which paragraph the fact first appears in, counting from 1.

    Nicholas, 15 December, on an answer he was otherwise happy with:
    "I would prefer the answers to be clearer sooner ... it wasn't
    until the second or third paragraph that I came across an easy to
    read digestible table that answers my question the best."

    Having the fact somewhere is what the probe measured until now. A
    member on a two-minute break scrolling past two paragraphs to
    reach it has been served worse than that score admits.
    """
    paragraphs = [p for p in re.split(r"\n\s*\n", (body or "").strip())
                  if p.strip()]
    for i, paragraph in enumerate(paragraphs, 1):
        if re.search(marker, paragraph, re.I):
            return i, len(paragraphs)
    return None, len(paragraphs)


def classify(said, marker, context, body):
    """Which of the four outcomes this answer is.

    Separated from the run loop so it can be exercised on written-out
    cases without a database, which is how the refusal regex was
    checked when this file was new. The case that matters is "thin":
    nothing refused, the fact in the excerpts, the fact not in the
    answer.
    """
    if not marker:
        # A question can be worth asking without a fact to look for.
        # The bare first-person questions below have no single right
        # figure -- the whole table is the answer -- but they have a
        # definite wrong outcome, which is a refusal. Scoring those
        # "answered (not scored)" would have called the 16 December
        # vacation refusal a pass.
        if said.startswith("REFUSED"):
            return "refused", said, None, None
        return "unscored", "answered (not scored)", None, None

    present = bool(re.search(marker, context, re.I))
    in_answer = bool(re.search(marker, body, re.I))

    # The fact first, the refusal phrase second. An answer can deliver
    # what was asked and hedge about something else in the same breath
    # -- "the premium is 5% above regular pay ... the contract does not
    # give a figure for X" -- and checking the refusal first scored
    # that as a refusal while the very next column of the same line
    # said the fact was in the answer. What matters is whether the
    # member got what they asked for.
    if in_answer:
        return "answered", "answered", present, in_answer

    # A refusal still has to report whether the fact was in hand --
    # refused-while-holding-the-answer is the single thing this file
    # was written to detect. Returning early here left present as
    # None, which the caller printed as "not in the excerpts".
    if said.startswith("REFUSED"):
        return "refused", said, present, in_answer
    if present:
        return ("thin", "THIN -- answered without the fact, which was there",
                present, in_answer)
    # Answered without the fact because the fact never arrived. A
    # retrieval problem, not an answering one, and the two want
    # opposite fixes.
    return ("answered", "answered; the fact was never retrieved",
            present, in_answer)


def main_(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="",
                    help="only questions containing this text")
    ap.add_argument("--k", type=int, default=main.NEIGHBORS)
    ap.add_argument("--runs", type=int, default=3,
                    help="ask each question this many times (default 3)")
    args = ap.parse_args(argv)

    asked = [q for q in QUESTIONS if args.only.lower() in q["q"].lower()]
    # refused / thin / answered / unscored, per kind. THIN is the one
    # this file was missing: the bot answered, the fact was sitting in
    # the excerpts, and the answer does not contain it. Nothing refuses,
    # every citation is real, and the member goes away without what
    # they asked for. That is the 12 December failure, and neither a
    # refusal regex nor a loose marker could see it.
    tally = {k: dict(refused=0, thin=0, answered=0, unscored=0, total=0)
             for k in ("JOIN", "SINGLE")}
    # Where the fact landed, across every answered ask. Buried is
    # anything past the first paragraph.
    placement = {"first": 0, "later": [], "answers": 0}

    unstable, always_failed = [], []
    for item in asked:
        marker = item.get("marker")
        print(f"\n{item['kind']:6} {item['q']}")
        print(f"       needs   {item['needs']}")
        seen = []

        for attempt in range(args.runs):
            try:
                chunks = main.follow_references(
                    main.retrieve(item["q"], k=args.k, plant=PLANT))
                answer = main.generate_answer(
                    item["q"], chunks, books=main.available_books(PLANT))
            except Exception as e:
                print(f"       ERR {type(e).__name__}: {str(e)[:80]}")
                continue

            said, body = verdict(answer)
            context = main.build_context(chunks)
            bucket, state, present, in_answer = classify(
                said, marker, context, body)
            seen.append(bucket)

            counts = tally[item["kind"]]
            counts["total"] += 1
            counts[bucket] += 1

            tag = f"  run {attempt + 1}" if args.runs > 1 else ""
            if marker is None:
                print(f"      {tag} {state}")
                # A refusal on a marker-less question is a real
                # finding, not an absence of one. Printing NOT SCORED
                # under it reads as "nothing to see here".
                if bucket != "refused":
                    print(f"       NOT SCORED: {item['unknown']}")
            else:
                place = ""
                if in_answer:
                    para, total_paras = where_in_answer(marker, body)
                    placement["answers"] += 1
                    if para == 1:
                        placement["first"] += 1
                    else:
                        placement["later"].append((item["q"], para))
                    place = (f", in paragraph {para} of {total_paras}"
                             + ("" if para == 1 else "  <-- buried"))
                print(f"      {tag} {state};  what it needed was "
                      f"{'IN the excerpts' if present else 'not in the excerpts'}"
                      f", {'in' if in_answer else 'NOT in'} the answer{place}")
            print(f"       {body.strip()[:200]!r}")

        # Refused and thin are both failures, so a question that is
        # refused once and thin twice has failed three times out of
        # three -- it is not unstable, it is reliably broken, and
        # calling it unstable buries the one finding in the set.
        # Unstable means the runs disagree about pass or fail.
        outcomes = {"answered" if b in ("answered", "unscored") else "failed"
                    for b in seen}
        if len(outcomes) > 1:
            unstable.append((item["q"], seen))
            print(f"       UNSTABLE: {', '.join(seen)}")
        elif outcomes == {"failed"}:
            always_failed.append((item["q"], seen))
            print(f"       FAILED EVERY RUN: {', '.join(seen)}")

    print("\n" + "-" * 62)
    for kind, c in tally.items():
        if c["total"]:
            print(f"  {kind:6} of {c['total']} asks: refused {c['refused']}, "
                  f"thin {c['thin']}, answered {c['answered']}"
                  + (f", unscored {c['unscored']}" if c["unscored"] else ""))

    # Three runs of the same ten questions produced three different
    # tallies on 13 December with no code change between them, and an
    # hour went into reading meaning off single-run differences of one
    # question. A question that lands differently run to run is a
    # question this probe cannot yet say anything about.
    if placement["answers"]:
        print(f"\n  The fact was in the first paragraph of "
              f"{placement['first']} of {placement['answers']} answers.")
        for question, para in placement["later"][:8]:
            print(f"    paragraph {para}: {question[:62]}")

    if always_failed:
        print(f"\n  Failed every one of {args.runs} runs:")
        for question, seen in always_failed:
            print(f"    {question[:58]:60} {', '.join(seen)}")
    if unstable:
        print(f"\n  Passed some runs and failed others -- read nothing "
              f"into these without more runs:")
        for question, seen in unstable:
            print(f"    {question[:58]:60} {', '.join(seen)}")
    if args.runs > 1 and not (always_failed or unstable):
        print(f"\n  Every question answered in all {args.runs} runs.")
    print("\n  REFUSED and THIN are both failures, and THIN is the one a"
          "\n  member notices least: real citations, nothing declined, the"
          "\n  fact missing. Joins failing and singles not = the prompt will"
          "\n  not assemble across two excerpts. Both = something wider.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main_())
