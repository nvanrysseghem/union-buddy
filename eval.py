#!/usr/bin/env python3
"""Check that Union Buddy finds the right section, and does not invent numbers.

    export OPENAI_API_KEY=$(gcloud secrets versions access latest --secret=OPENAI_API_KEY)
    python eval.py                 # retrieval only -- fast, a few cents
    python eval.py --answers       # also generate and check each answer
    python eval.py --only pension  # questions whose expected book matches

Exits non-zero when anything fails, so it can gate a deploy.

Two things are checked, and neither needs anyone to have written down what
the contract says -- which matters, because an expected answer typed from
memory is just another thing that can be wrong:

  RETRIEVAL  the chunk that answers the question has to come back in the top
             k. This is the part of the system nobody had measured. A
             question can be answered fluently and still be answered from
             the wrong book.

  INVENTION  every number in the answer has to appear somewhere in the
             excerpts the model was given. A figure that is in the answer
             but not in the contract was made up, and for a contract tool
             that is the worst thing that can happen. This catches it
             without anyone knowing the right figure in advance.
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import main   # the real retrieval and prompt, not a copy of them

HERE = Path(__file__).parent
PLANT = "sterling-heights"

# Years and section numbers are everywhere in contract prose and carry no
# risk; what matters is a money amount or a count the model supplied itself.
NUMBER = re.compile(r"\$?\d[\d,]*(?:\.\d+)?%?")


# "1) ... 2) ..." is how the model lays out a formula in steps, and a
# step number is not a figure from the contract. On 14 December a
# correct profit-sharing answer was failed for the 2 in "plus 2)
# Eligible Profit Share Amount". The contract's own style keeps both
# parens -- "two (2) weeks", "(a)--", "(i)" -- so a digit with a
# closing paren and no opening one is an enumeration, not a quotation.
# Anchored to the start of a line, which is where a list marker lives
# and where "2.0%" never does. The first version matched "N)" only and
# the very next run came back with "2." instead.
LIST_MARKER = re.compile(r"^[ \t]{0,8}\d{1,2}[.)](?=\s)", re.M)


def numbers_in(text):
    text = LIST_MARKER.sub(" ", text)
    return {m.group(0).lstrip("$").rstrip("%").replace(",", "")
            for m in NUMBER.finditer(text)}


def supplied_dates(now=None):
    """Numbers rule 1 of the prompt hands the model, and tells it to use.

    "Today is Sunday, 13 December 2026 ... when the question says 'this
    year', 'next', 'upcoming', work out what that means from today's
    date and answer about those dates."

    So the year is input, exactly like the excerpts and the question,
    and subtracting the other two while keeping this one made the check
    flag the prompt for obeying itself: on 13 December three of four
    failures were the string 2026. The adjacent years go too -- "the
    2027 contract year" is what rule 1 asks for when a member says
    "next".

    The month is NOT exempt. The prompt spells it ("December"), so a
    bare 12 in an answer came from somewhere else and is worth seeing.
    """
    # main.py builds rule 1's date with datetime.now(main.PLANT_TZ), so
    # this has to as well. A naive now() is UTC in the Cloud Shell, and
    # after 7pm Eastern that is tomorrow: on the evening of 13 December
    # the prompt told the model "Sunday, 13 December 2026", the model
    # wrote 13 as instructed, and this check exempted 14 and flagged
    # the 13 as invented. Two of three failures in that run were the
    # checker disagreeing with the prompt about what day it is.
    now = now or datetime.now(main.PLANT_TZ)
    return ({str(now.year + n) for n in (-1, 0, 1)} | {str(now.day)})


def trail(citation, source):
    """The citation without the book name it opens with.

    Targets are matched against this, not the raw breadcrumb. One book is
    called "Exhibits C-F (SUB, Profit Sharing, Legal)", so a target of
    "PROFIT SHARING" matched every chunk in it -- including GROUP LEGAL
    SERVICES -- and the question scored a pass whatever came back.
    """
    citation = citation or ""
    if source and citation.startswith(source):
        return citation[len(source):].lstrip(" >") or citation
    return citation


def check_targets(questions, books=Path("books")):
    """Warn where a target matches more than one section of its book.

    expect_citation is a substring, and a short one quietly matches the
    wrong place: "Early Retirement" also matched SPECIAL EARLY RETIREMENT,
    and "OVERTIME" matched the skilled trades overtime procedure. Retrieval
    then returns the wrong section and the eval calls it a pass. This reads
    the chunk files -- no embeddings, no API calls -- and says which targets
    cannot tell two sections apart.
    """
    import json as _json
    from collections import defaultdict

    files = sorted(books.glob("*.chunks.json"))
    if not files:
        print(f"No chunk files in {books}/ -- cannot check targets.")
        return 0

    by_source = defaultdict(set)
    for f in files:
        with open(f) as fh:
            for c in _json.load(fh):
                by_source[c["source"]].add(c["citation"])

    loose, missing = [], []
    for n, q in enumerate(questions, 1):
        want, source = q["expect_citation"].lower(), q["expect_source"]
        if source not in by_source:
            missing.append((n, q, f"no book named {source!r} in the index"))
            continue
        hits = sorted(c for c in by_source[source]
                      if want in trail(c, source).lower())
        # A target that matches a section AND a subsection of it is not
        # ambiguous -- the subsection is inside the section, so either is
        # the right place. Only matches in different branches of the book
        # mean the target cannot tell two places apart.
        roots = []
        for h in sorted(hits, key=len):
            if not any(h.startswith(r) for r in roots):
                roots.append(h)
        if not hits:
            missing.append((n, q, "matches no section in that book"))
        elif len(roots) > 1:
            loose.append((n, q, roots))

    for n, q, why in missing:
        print(f"  MISSING  {n}. {q['q'][:58]}")
        print(f"           {q['expect_citation']!r}: {why}")
    for n, q, hits in loose:
        print(f"  LOOSE    {n}. {q['q'][:58]}")
        print(f"           {q['expect_citation']!r} matches {len(hits)} sections:")
        for h in hits[:6]:
            print(f"             {h}")
        if len(hits) > 6:
            print(f"             ...and {len(hits) - 6} more")

    bad = len(loose) + len(missing)
    if not bad:
        print(f"  All {len(questions)} targets name exactly one section.")
    else:
        print(f"\n  {bad} of {len(questions)} targets need tightening.")
    return bad


def check_retrieval(q, chunks):
    """Did the expected section come back, and at what rank?"""
    for rank, c in enumerate(chunks, 1):
        if c.get("source") != q["expect_source"]:
            continue
        if q["expect_citation"].lower() in trail(c.get("citation"),
                                                 c.get("source")).lower():
            return rank, c
    return None, None


EXCERPT = 600


def excerpt(chunk):
    """The chunk's contract text, without the breadcrumb prepended for
    embedding. The sheet prints the citation on its own line already, so
    repeating it here only eats into the 600 characters of real text."""
    text = chunk.get("text") or ""
    crumb = " > ".join(p for p in chunk.get("heading_path") or [] if p)
    if crumb and text.startswith(crumb):
        text = text[len(crumb):]
    return "> " + text.strip()[:EXCERPT].replace("\n", "\n> ")


def review(questions, k):
    """A sheet for judging whether each question is aimed at the right place.

    Checking my guesses against the books means knowing the books. Reading
    what a member would actually be shown and saying whether it answers the
    question does not -- so that is what this prints: the question, the top
    excerpt retrieval returns for it, and the excerpt of the section the
    test expects, when those differ.
    """
    print("# Eval targets, for checking by hand\n")
    print("For each question: does the text below answer it? If it does, the")
    print("target is right. If it does not, note the section that should have")
    print("come back and I will change the target.\n")
    print("`AIMED AT` is what the test demands. `TOP HIT` is what retrieval")
    print("actually ranks first -- when they differ, one of them is wrong.\n")

    for n, q in enumerate(questions, 1):
        search_for, _ = main.condense(q["q"], main.clean_history(q.get("history")))
        chunks = main.follow_references(
            main.retrieve(search_for, k=k, plant=PLANT))
        rank, hit = check_retrieval(q, chunks)

        print(f"\n---\n\n## {n}. {q['q']}")
        if q.get("history"):
            print(f"\n*asked after:* {q['history'][0]['text']}")
            if search_for != q["q"]:
                print(f"\n*searched for:* {search_for}")
        print(f"\n**AIMED AT** `{q['expect_source']} > {q['expect_citation']}`"
              f"{'' if rank else '  -- NOT FOUND'}")

        top = chunks[0] if chunks else None
        if top:
            print(f"\n**TOP HIT** {main.short_citation(top)}\n")
            print(excerpt(top))

        # Only show the aimed-at section separately when it is not the top
        # hit; otherwise the sheet says the same thing twice.
        if hit is not None and hit is not top:
            print(f"\n**AIMED-AT SECTION** (rank {rank}) {main.short_citation(hit)}\n")
            print(excerpt(hit))

        print("\n**Right section?**  yes / no -- if no, which:")
    return 0


def main_(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--answers", action="store_true",
                    help="also generate each answer and check it for invented numbers")
    ap.add_argument("--only", default="",
                    help="only questions whose expected book contains this text")
    ap.add_argument("--k", type=int, default=main.NEIGHBORS)
    ap.add_argument("--review", action="store_true",
                    help="write a markdown sheet for checking the targets by hand")
    ap.add_argument("--targets", action="store_true",
                    help="check the targets name one section each, and stop "
                         "(reads the chunk files; no embeddings, no cost)")
    args = ap.parse_args(argv)

    spec = json.loads((HERE / "eval_questions.json").read_text())
    questions = [q for q in spec["questions"]
                 if args.only.lower() in q["expect_source"].lower()]

    if args.targets:
        return 1 if check_targets(questions) else 0

    if args.review:
        return review(questions, args.k)

    preflight()

    failures, warnings, gaps = [], [], []
    number_warnings = []
    print(f"{len(questions)} questions, k={args.k}"
          f"{', generating answers' if args.answers else ''}\n")

    errors = []
    for q in questions:
        # retrieve() retries transient gRPC drops itself. If one still gets
        # through, record it and keep going: losing thirty answered questions
        # because the thirty-first hit a ping timeout is no way to run a check.
        try:
            # A question may carry the turns that came before it. Those go
            # through the same condense step the site uses, so a follow-up
            # that only makes sense in context is checked the way a member
            # actually asks it.
            search_for, _reuse = main.condense(
                q["q"], main.clean_history(q.get("history")))

            # A question carrying "condensed" is scored on the rewrite
            # written down here, not the one the model produced today.
            # "What about for a parent?" came back as "...when my parent
            # dies?" one night and "...when a parent dies?" the next, and
            # that one word decides whether retrieval lands on (81)
            # Bereavement Pay or (329) Paid Parental Leave. Scoring
            # retrieval through a sentence the model rewrites each run
            # means the number moves on its own, which is how two real
            # regressions got blamed on noise and one night of noise got
            # blamed on a real change.
            #
            # condense() still runs, and drift still gets reported -- as a
            # warning, because it is a different thing from retrieval
            # going wrong and should not be counted as one.
            pinned = q.get("condensed")
            live = search_for
            if pinned:
                # Only shout when the rewrite has really moved. "when my
                # parent dies" against "when a parent dies" is a word in
                # ten and would fire on almost every run, and a warning
                # that always fires is one nobody reads -- which is the
                # failure we just spent the night on, in miniature.
                if overlap(search_for, pinned) < 0.7:
                    warnings.append(
                        f"{q['q'][:40]}: condense has drifted to "
                        f"{search_for[:52]!r}")
                search_for = pinned
            # Same path /chat takes, cross-references included. Calling
            # retrieve() alone meant the harness was not testing what a
            # member hits, and a question meant to prove references are
            # followed passed because ordinary search happened to find the
            # section anyway.
            found = main.retrieve(search_for, k=args.k, plant=PLANT)
            searched = {id(c) for c in found}
            chunks = main.follow_references(found)
            followed = [c for c in chunks if id(c) not in searched]
        except Exception as e:
            print(f"  ERR   {q['q'][:62]}")
            print(f"        {type(e).__name__}: {str(e)[:90]}")
            errors.append(q["q"])
            continue
        rank, hit = check_retrieval(q, chunks)

        # The pin keeps the score still; the member gets the live rewrite.
        # On 12 December those came apart: "And for a parent?" was left
        # unchanged by condense, "for a parent" retrieved Paid Parental
        # Leave, and someone asking about a death in the family was given
        # the rules for having a baby. Scored on the pin alone, the suite
        # would have called that a pass.
        if pinned and rank is not None and live != pinned:
            try:
                as_asked = main.follow_references(
                    main.retrieve(live, k=args.k, plant=PLANT))
            except Exception:
                as_asked = []
            if as_asked and check_retrieval(q, as_asked)[0] is None:
                print(f"  LIVE  {q['q'][:62]}")
                print(f"        condense gave {live[:58]!r}")
                print(f"        which retrieves "
                      f"{(as_asked[0].get('citation') or '?')[:54]}")
                print(f"        wanted {q['expect_citation'][:54]}")
                failures.append(f"{q['q'][:38]}: wrong as actually asked")
                continue

        if rank is None:
            # Show the citations, not the book names: "got back: Savings
            # Plan" reads like the citation had no section in it, when what
            # actually happened is that five Savings Plan sections came back
            # and none of them was the one expected. Different problem.
            # A question that fails for a reason already understood and
            # written down is not the same as one that broke today. Both
            # stay red; only the second should make the run fail, or the
            # count stops meaning anything.
            gap = q.get("known_gap")
            print(f"  {'GAP ' if gap else 'MISS'}  {q['q'][:62]}")
            print(f"        wanted {q['expect_source']} > {q['expect_citation']}")
            for c in chunks[:5]:
                cite = (c.get("citation") or c.get("source") or "?")
                page = f"  p{c['page']}" if c.get("page") else ""
                print(f"        got   {cite[:78]}{page}")
            if gap:
                print(f"        known gap: {gap}")
                gaps.append(q["q"])
            else:
                failures.append(q["q"])
            continue

        note = f"rank {rank}"

        # Some questions exist to prove a cross-reference was followed. If
        # ordinary search turned the section up on its own the question is
        # still answered, but it has stopped testing what it was written
        # for, and silently passing is how a check rots.
        if q.get("expect_followed"):
            if hit in followed:
                note += "  followed"
            else:
                print(f"  STALE {q['q'][:62]}  ({note})")
                print("        found by ordinary search, so this no longer "
                      "tests cross-reference following")
                warnings.append(f"{q['q'][:50]}: no longer tests following")

        if q.get("history"):
            note += f'  via "{search_for[:44]}"'

        # A page that is out by a page or two is the chunk starting just
        # before or after the section; further than that is a real drift.
        want_page = q.get("expect_page")
        if want_page and hit.get("page") and abs(hit["page"] - want_page) > 2:
            note += f"  PAGE {hit['page']}, expected {want_page}"
            warnings.append(f"{q['q'][:50]}: page {hit['page']} vs {want_page}")

        if not args.answers:
            print(f"  ok    {q['q'][:62]}  ({note})")
            continue

        try:
            answer = main.generate_answer(q["q"], chunks,
                                          books=main.available_books(PLANT))
        except Exception as e:
            print(f"  ERR   {q['q'][:62]}  ({note})")
            print(f"        {type(e).__name__}: {str(e)[:90]}")
            errors.append(q["q"])
            continue
        context = main.build_context(chunks)
        invented = (numbers_in(answer) - numbers_in(context)
                    - numbers_in(q["q"]) - supplied_dates())

        # A warning, not a failure. This check has fired eight times
        # across 13-14 December and been wrong eight times: the current
        # year, the day of the month in the wrong timezone, a step
        # number written "2)", the same step number written "2.". It
        # has never once caught the bot inventing a figure.
        #
        # It still earns its place as something to glance at -- a
        # fabricated number is the worst thing this site could do to a
        # member, and the snippet makes it a two-second read. But a
        # check whose every firing has been its own bug should not be
        # able to turn a good run red, because twice now that reading
        # nearly became a diagnosis.
        problems = []
        if "Unofficial" not in answer:
            problems.append("missing the unofficial line")

        if invented:
            number_warnings.append(q["q"])
            print(f"  look  {q['q'][:62]}  ({note})")
            print(f"        numbers not in the contract: {sorted(invented)}")
            # The sentence the number is in, so the flag can be judged
            # without running the question again. A bare ['5'] says
            # nothing about whether the model invented a figure or
            # wrote "5 years" where the contract spells "five (5)",
            # and the difference is the whole verdict.
            for number in sorted(invented):
                for found in list(re.finditer(rf"\b{re.escape(number)}\b",
                                              answer))[:2]:
                    start = max(0, found.start() - 70)
                    snippet = answer[start:found.end() + 70].replace("\n", " ")
                    print(f"        ...{snippet}...")

        if problems:
            print(f"  FAIL  {q['q'][:62]}  ({note})")
            for p in problems:
                print(f"        {p}")
            failures.append(q["q"])
        else:
            print(f"  ok    {q['q'][:62]}  ({note})")

    if number_warnings:
        print(f"\n  {len(number_warnings)} answer(s) carried a number that "
              f"is not in the excerpts, shown above as \"look\".")
        print("  Every firing of this check so far has been the check's own "
              "bug, so read the\n  snippet before believing it -- but read "
              "it, because a made-up figure is the\n  worst thing this site "
              "could tell a member.")

    passed = len(questions) - len(failures) - len(errors) - len(gaps)
    print(f"\n  {passed}/{len(questions)} passed")
    if errors:
        print(f"  {len(errors)} could not be run (network, not a wrong answer):")
        for e in errors:
            print(f"    - {e}")
    if gaps:
        print(f"  {len(gaps)} known gap(s), red on purpose:")
        for g in gaps:
            print(f"    - {g}")
    for w in warnings:
        print(f"  warning: {w}")
    if failures:
        print(f"\n  {len(failures)} failed:")
        for f in failures:
            print(f"    - {f}")
    return 1 if (failures or errors) else 0


def overlap(a, b):
    """Share of the shorter rewrite's words that the other one also has."""
    wa = set(re.findall(r"[a-z]{3,}", (a or "").lower()))
    wb = set(re.findall(r"[a-z]{3,}", (b or "").lower()))
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / min(len(wa), len(wb))


def stop(*lines):
    """Exit with a message every line of which survives a grep filter.

    ./check pipes this through grep so a three-minute run is watchable.
    The first version of the Firestore stop printed its reason on
    continuation lines, none of which matched a pattern -- so the
    terminal showed "STOP -- Firestore is not reachable." and nothing
    about why, which is the exact failure the check script's own header
    warns about. Every line carries the marker now.
    """
    sys.exit("\n" + "\n".join(f"  STOP  {line}".rstrip() for line in lines)
             + "\n")


def preflight():
    """One call to the answer model, before any question is asked.

    On 11 December this suite reported 31/35 while every answer on the
    live site was a 500: gpt-5-mini had been deprecated, retrieval was
    untouched, and a retrieval score cannot see that. Worse, condense()
    catches its own failure and searches the question as typed, so the
    only symptom was two follow-ups quietly missing -- which read as a
    retrieval regression and cost about three hours of chasing.

    A run that cannot generate an answer is not a run with a couple of
    failures. It is not a run, and it must not print a score that looks
    like one.

    The same goes for the database. On 13 December Cloud Shell's
    metadata server stopped handing out credentials -- "service account
    info is missing 'email' field" -- and every Firestore call retried
    for its full 300-second timeout before failing. Thirty-six
    questions of that is three hours of a run that was never going to
    produce a number. One read, with a short deadline, says so in a
    second.
    """
    try:
        main.db.document("_meta/embedding").get(timeout=20)
    except Exception as e:
        stop("Firestore is not reachable.",
             f"{type(e).__name__}: {str(e)[:200]}",
             "",
             "If this says the metadata server is missing an 'email'",
             "field, it is the shell's credentials, not the code:",
             "restart the Cloud Shell VM and open a new terminal.")

    try:
        main.openai.chat.completions.create(
            model=main.ANSWER_MODEL,
            messages=[{"role": "user", "content": "Reply with: ok"}])
    except Exception as e:
        stop("The answer model is not usable.",
             f"{main.ANSWER_MODEL}: {type(e).__name__}: {str(e)[:160]}",
             "",
             "Retrieval may be perfectly fine. The site cannot answer",
             "anything, so no score from this run would mean anything.")


if __name__ == "__main__":
    sys.exit(main_())
