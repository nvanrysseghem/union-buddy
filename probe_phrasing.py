"""Does one question survive being asked ten different ways?

On 16 December three near-identical askings of "what days off do I have
available?" produced three different answers. One had the seniority
table. One had no table and no holiday list. One crushed the seven
bands into a single cell and printed literal <br><br> at the member.

Nothing was broken in a way the eval could see. The eval scores which
section comes back, and the right sections came back every time. The
difference was downstream of retrieval, and it only showed up because a
human typed the question three times and looked at six screenshots.

That does not scale, and "I want the answer to be correct and complete
every time" is not a thing three hand-typed questions can establish.
So this asks ONE question many ways, many times, and reports how often
the complete answer came back.

    python3 probe_phrasing.py                  every phrasing, 3 runs
    python3 probe_phrasing.py --runs 5
    python3 probe_phrasing.py --only holiday   phrasings matching text

WHAT COUNTS AS COMPLETE

Not a list of figures typed in here from memory. On 16 December a
marker in the other probe was "61%", read off the wrong page, and it
drove four commands and two commits before anyone checked it. The
contract text is not in the repo, so any figure written into this file
is a figure somebody remembered, and a probe built on remembered
figures reports a verdict either way and both are meaningless.

Instead the standard is derived from the excerpts on every run:

  REACHED   each section the floor guarantees is actually in context
  CITED     the answer cites that section
  CARRIED   the table rows in that section's chunks reached the answer,
            leaving out dates already past (main.is_owed decides)

CARRIED is the one that matters and the one nothing else measures. A
section can be retrieved, cited, and summarized into a sentence that
drops six of seven seniority bands. That answer looks careful, cites
correctly, and sends the member away with the wrong number. It is the
12 December failure wearing a citation.

Comparing rows rather than figures also means this file does not go
stale when the contract is renegotiated. The excerpts move, the
standard moves with them.
"""
import argparse
import sys

import main

PLANT = "sterling-heights"

# The three things a member means by "days off". Nicholas named these
# on 16 December: holidays, PAA days, vacation days. They are also
# exactly what ANSWER_FLOORS guarantees into context, so if one is
# missing from the answer the fault is downstream of retrieval and this
# probe can say which stage lost it.
#
# Kept as section numbers, not titles, because the answer cites
# numbers. The titles are here for the report only.
WANTED = [
    ("79", "Vacation Time Off"),
    ("95", "Holidays Designated"),
    ("104", "Payment Schedules"),
]

# Ten ways a member types the same question. Capitalisation is a real
# variable, not padding: on 16 December "what days off do i have
# available?" and "what days off do I have available?" returned
# different sections, because a phone keyboard capitalises the first
# letter and the member's thumb does not. Both forms are here on
# purpose, and so is the one that drops the question mark.
PHRASINGS = [
    "what days off do i have available?",
    "What days off do I have available?",
    "what days off do I have available?",
    "how much time off do I get",
    "What time off am I entitled to?",
    "how many vacation days do i get",
    "what are my paid days off",
    "Do I get holidays off and how many vacation days?",
    "time off",
    "What's my total time off for the year?",
]


def rows_of(chunk):
    """Every table row in one chunk, as table_rows gives them."""
    rows = []
    for table in main.markdown_tables(chunk.get("text") or ""):
        rows.extend(main.table_rows(table))
    return rows


def rows_in(answer):
    rows = set()
    for table in main.markdown_tables(answer):
        rows.update(main.table_rows(table))
    return rows


def cites(answer, number):
    """The same test the site applies, so the two cannot disagree."""
    return main.cites(answer, number)


def inspect(question, k, runs):
    """Ask one phrasing `runs` times. Return a row per run."""
    out = []
    today = main.datetime.now(main.PLANT_TZ).date()
    for attempt in range(runs):
        try:
            chunks = main.follow_references(
                main.retrieve(question, k=k, plant=PLANT))
            answer = main.generate_answer(
                question, chunks, books=main.available_books(PLANT))
        except Exception as e:
            out.append({"error": f"{type(e).__name__}: {str(e)[:70]}"})
            continue

        in_answer = rows_in(answer)
        result = {"error": None, "sections": {}, "answer": answer}

        for number, _title in WANTED:
            # Every chunk that belongs to this section, however it got
            # into context -- search hit, section-finishing, or floor.
            mine = [c for c in chunks
                    if main.SECTION_KEY.search(c.get("citation") or "")
                    and main.SECTION_KEY.search(
                        c.get("citation") or "").group(1) == number]
            expected = []
            for c in mine:
                # Only rows this question is owed. Counting all of (95)
                # scored "83/83" for printing three years of finished
                # holidays, and marked a clean answer down.
                expected.extend(
                    r for r in rows_of(c)
                    if main.is_owed(r, question, today))

            carried = [r for r in expected if r in in_answer]
            result["sections"][number] = {
                "reached": bool(mine),
                "cited": cites(answer, number),
                # Only in the line the code adds after two misses.
                "pointed": not cites("\n".join(
                    x for x in answer.splitlines()
                    if not x.startswith(tuple(main.SEE_ALSO.values()))),
                    number),
                "rows": len(expected),
                "carried": len(carried),
            }
        out.append(result)
    return out


def label(section):
    """state_of, refined for the report.

    DROPPED covers two different situations and the difference decides
    who fixes it. If the section's rows are nowhere in the answer, the
    member lost the content. If the rows ARE there and only the
    citation is missing, the member got the figures and cannot see
    where they came from -- a smaller fault, and a different one.
    """
    state = state_of(section)
    if state == "DROPPED" and section["carried"]:
        return "UNCITED"
    return state


def state_of(section):
    """One word for what happened to one section in one run."""
    if not section["reached"]:
        return "LOST"        # retrieval and the floor both missed it
    if not section["cited"]:
        return "DROPPED"     # in context, absent from the answer
    if section.get("pointed"):
        return "POINTED"     # left out twice; the code named it instead
    if section["rows"] and section["carried"] < section["rows"]:
        return "THIN"        # cited, but rows went missing
    return "ok"


def main_(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="",
                    help="only phrasings containing this text")
    ap.add_argument("--k", type=int, default=main.NEIGHBORS)
    ap.add_argument("--runs", type=int, default=3,
                    help="ask each phrasing this many times (default 3)")
    ap.add_argument("--show", action="store_true",
                    help="print each answer in full")
    args = ap.parse_args(argv)

    asked = [p for p in PHRASINGS if args.only.lower() in p.lower()]
    if not asked:
        print(f"No phrasing contains {args.only!r}")
        return 1

    print(f"{len(asked)} phrasing(s) x {args.runs} run(s) = "
          f"{len(asked) * args.runs} questions, k={args.k}")
    print("Complete means all three sections reached, cited, and every "
          "table row carried.\n")

    complete = total = 0
    worst = {}          # section number -> worst state seen
    failures = []

    for question in asked:
        runs = inspect(question, args.k, args.runs)
        states = []
        for i, run in enumerate(runs, 1):
            if run["error"]:
                print(f"  ERR  {question[:50]:52} run {i}  {run['error']}")
                states.append("ERR")
                continue

            total += 1
            per = {num: label(run["sections"][num]) for num, _t in WANTED}
            ok = set(per.values()) == {"ok"}
            complete += ok
            states.append("ok" if ok else "FAIL")

            for num, state in per.items():
                if state != "ok":
                    worst.setdefault(num, []).append(state)

            def shape(num):
                sec = run["sections"][num]
                if not sec["rows"]:
                    return f"({num}) {per[num]}"
                return (f"({num}) {per[num]} "
                        f"{sec['carried']}/{sec['rows']} rows")

            detail = "  ".join(shape(num) for num, _t in WANTED)
            mark = "ok  " if ok else "FAIL"
            print(f"  {mark} {question[:50]:52} run {i}  {detail}")
            if not ok:
                failures.append((question, i, detail))
            if args.show:
                shown = run["answer"].replace("\n", "\n       ")
                print("       " + "-" * 60)
                print("       " + shown)
                print("       " + "-" * 60)

        if len(set(s for s in states if s != "ERR")) > 1:
            print(f"       UNSTABLE across runs: {', '.join(states)}")

    print(f"\n  {complete}/{total} complete")

    if worst:
        print("\n  Where it went wrong:")
        for num, title in WANTED:
            states = worst.get(num)
            if not states:
                continue
            counts = {s: states.count(s) for s in sorted(set(states))}
            said = ", ".join(f"{v}x {k}" for k, v in counts.items())
            print(f"    ({num}) {title:22} {said}")
        print("\n    LOST     never reached context -- retrieval or the floor")
        print("    DROPPED  was in context, answer never cited it -- prompt")
        print("    UNCITED  rows reached the answer, the citation did not")
        print("    POINTED  left out twice, so the site added a See also line")
        print("    THIN     cited, but table rows went missing -- "
              "prompt or restore_tables")

    # The point of this file. One green run proves nothing; the
    # standard is every time.
    if total and complete == total:
        print(f"\n  Complete on every one of {total} asks.")
    else:
        print(f"\n  NOT complete every time: {total - complete} of {total} "
              f"asks were missing something a member asked for.")
    return 0 if total and complete == total else 1


if __name__ == "__main__":
    sys.exit(main_())
