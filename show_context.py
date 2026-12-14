"""Print exactly what the model is handed for one question, and what it said.

The probe counts refusals. It does not show you the thing the model was
looking at when it refused, and three times now a guess about that has
been wrong before anyone read it.

So this prints the whole of it, untruncated and in order: every chunk
retrieved, what following references added, the assembled context as the
prompt sees it, and the answer that came back. Nothing is summarised --
summarising is what keeps going wrong.

    ./check context "How much vacation do I get with 12 years in?"
    ./check context --no-answer "..."     retrieval only, no API spend
    ./check context --grep '\\b100\\b' "..."   also say where a fact lands
"""
import argparse
import re
import sys

import main

PLANT = "plants.sterling-heights"

SECTION_OF = re.compile(r"\((\d{1,3})\)")
EMPTY = type("NoMatch", (), {"group": staticmethod(lambda _n: None)})()


def rule(label):
    print(f"\n{'=' * 70}\n{label}\n{'=' * 70}")


def main_(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--k", type=int, default=main.NEIGHBORS)
    ap.add_argument("--plant", default=PLANT)
    ap.add_argument("--no-answer", action="store_true",
                    help="retrieval only -- do not call the answer model")
    ap.add_argument("--grep", default="",
                    help="regex for a fact: say which chunk holds it")
    ap.add_argument("--sections", default="",
                    help="keep only these sections, e.g. 104,79 -- the "
                         "dilution test: does the model join when the "
                         "noise is gone?")
    args = ap.parse_args(argv)

    found = main.retrieve(args.question, k=args.k, plant=args.plant)

    # follow_references appends to the list it is given and hands the
    # same list back, so this has to be counted BEFORE the call. Taken
    # after, every chunk looks like a search hit -- which is exactly how
    # the first run of this file labelled three followed sections as
    # search results and nearly cost another wrong diagnosis.
    searched = len(found)
    whole = main.follow_references(found)

    # The dilution test. The vacation question is refused every run
    # with both halves of the answer in the context, and the context
    # also carries sections about returning from the armed forces and
    # discontinued operations. Two explanations fit: the model will
    # not take the second step, or the second step is buried. Keeping
    # only the sections that matter separates them -- if it joins them
    # here, the problem is what surrounds them.
    if args.sections:
        want = {s.strip().strip("()") for s in args.sections.split(",")}
        kept = [c for c in whole
                if (SECTION_OF.search((c.get("citation") or "").split(">")[-1])
                    or EMPTY).group(1) in want]
        if not kept:
            print(f"No chunk of section(s) {args.sections} is in the "
                  f"{len(whole)} retrieved. Nothing to test.")
            return 1
        print(f"\nDILUTION TEST: {len(whole)} chunks cut to {len(kept)}, "
              f"keeping only {args.sections}.")
        searched = min(searched, len(kept))
        whole = kept

    rule(f"RETRIEVED  k={args.k}  {args.question}")
    for i, c in enumerate(whole, 1):
        text = c.get("text", "")
        how = "search" if i <= searched else "FOLLOWED"
        print(f"\n--- {i}. [{how}] {main.short_citation(c)}"
              f"   ({len(text)} chars)")
        print(text)

    context = main.build_context(whole)
    print(f"\n{len(whole)} chunks ({searched} searched, "
          f"{len(whole) - searched} followed), "
          f"{len(context)} characters of context.")

    if args.grep:
        pattern = re.compile(args.grep, re.I)
        hits = [f"{i}. {main.short_citation(c)}"
                for i, c in enumerate(whole, 1)
                if pattern.search(c.get("text", ""))]
        print(f"\n/{args.grep}/ is in: "
              + (", ".join(hits) if hits else "NONE of the excerpts"))

    if args.no_answer:
        return 0

    rule("ANSWER")
    answer = main.generate_answer(
        args.question, whole, books=main.available_books(args.plant))
    print(answer)

    if args.grep:
        print(f"\n/{args.grep}/ in the answer: "
              f"{bool(re.search(args.grep, answer, re.I))}")
    return 0


if __name__ == "__main__":
    sys.exit(main_())
