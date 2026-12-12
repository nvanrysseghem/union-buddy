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
QUESTIONS = [
    # --- answers that have to be assembled from two places ----------
    {"kind": "JOIN", "q": "How much vacation do I get with 12 years in?",
     "needs": "(104) hours-by-seniority table + (79)(c) hours -> full weeks",
     "marker": r"\b100\b|\b2\.5\b|\bweeks\b"},
    {"kind": "JOIN", "q": "How much group life insurance do I have?",
     "needs": "Article II Section 1 pointer + Section 9 schedule",
     "marker": r"\$\s?\d{2},\d{3}|\bschedule of benefits\b"},
    {"kind": "JOIN", "q": "If I take a bereavement day, what am I paid?",
     "needs": "(81) days + how a day is paid",
     "marker": r"\bhours\b|\bstraight time\b|\bbase\b|\bpay\b"},
    {"kind": "JOIN", "q": "I have 6 years in. How many hours of PAA do I get?",
     "needs": "(104) table, second column",
     "marker": r"\b40\s*hours\b"},
    {"kind": "JOIN",
     "q": "How much notice do I get before an indefinite layoff, "
          "and does my seniority carry?",
     "needs": "(61) layoff + the seniority sections it is read with",
     "marker": r"\bseniority\b"},

    # --- answers that sit whole in one section (the control) --------
    {"kind": "SINGLE", "q": "How many bereavement days do I get for a parent?",
     "needs": "(81) relationship chart",
     "marker": r"\bfive\b|\b5\b"},
    {"kind": "SINGLE", "q": "How long is the probationary period for a new hire?",
     "needs": "(45) Probationary Employees",
     "marker": r"\b90\b|\bninety\b|\bdays\b"},
    {"kind": "SINGLE", "q": "Can I transfer to a different department in my plant?",
     "needs": "(66) Transfer of Employees within the Plant",
     "marker": r"\bapplication\b|\bdepartment\b"},
    {"kind": "SINGLE", "q": "What is the shift premium for afternoons?",
     "needs": "the shift premium section",
     "marker": r"%|\bcents\b|\bpremium\b"},
    {"kind": "SINGLE", "q": "Do I get paid for jury duty?",
     "needs": "(82) Jury Duty",
     "marker": r"\byes\b|\bpaid\b|\bdifference\b"},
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
    r"|check with your committeeperson", re.I)


def verdict(answer):
    body = DISCLAIMER.sub("", answer or "")
    hit = REFUSAL.search(body)
    return (f"REFUSED ({hit.group(0)[:28]})" if hit else "answered"), body


def main_(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="",
                    help="only questions containing this text")
    ap.add_argument("--k", type=int, default=main.NEIGHBORS)
    args = ap.parse_args(argv)

    asked = [q for q in QUESTIONS if args.only.lower() in q["q"].lower()]
    counts = {"JOIN": [0, 0], "SINGLE": [0, 0]}   # [refused, total]

    for item in asked:
        try:
            chunks = main.follow_references(
                main.retrieve(item["q"], k=args.k, plant=PLANT))
            answer = main.generate_answer(
                item["q"], chunks, books=main.available_books(PLANT))
        except Exception as e:
            print(f"\n{item['kind']:6} {item['q']}")
            print(f"       ERR {type(e).__name__}: {str(e)[:80]}")
            continue

        said, body = verdict(answer)
        counts[item["kind"]][1] += 1
        if said.startswith("REFUSED"):
            counts[item["kind"]][0] += 1

        # A refusal while the marker is sitting in the excerpts is the
        # case this file exists for: everything needed was present.
        context = main.build_context(chunks)
        present = bool(re.search(item["marker"], context, re.I))
        in_answer = bool(re.search(item["marker"], body, re.I))

        print(f"\n{item['kind']:6} {item['q']}")
        print(f"       needs   {item['needs']}")
        print(f"       {said};  what it needed was "
              f"{'IN the excerpts' if present else 'not in the excerpts'}"
              f", {'in' if in_answer else 'NOT in'} the answer")
        for c in chunks[:4]:
            print(f"         {(c.get('citation') or '')[:72]}")
        print(f"       {body.strip()[:200]!r}")

    print("\n" + "-" * 62)
    for kind, (bad, total) in counts.items():
        if total:
            print(f"  {kind:6} refused {bad} of {total}")
    print("\n  Joins refused and singles not = the prompt will not assemble"
          "\n  an answer across two excerpts. Both refused = something wider."
          "\n  Neither = the vacation case was a one-off.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main_())
