"""Reading members' reports back. Every one here is invented."""
import types
from datetime import datetime, timezone
from pathlib import Path

import read_feedback


class Reports:
    def __init__(self, **docs):
        self.docs = docs

    def stream(self):
        return [types.SimpleNamespace(id=i, to_dict=lambda d=d: dict(d))
                for i, d in self.docs.items()]

    def document(self, i):
        return types.SimpleNamespace(update=lambda d: self.docs[i].update(d))


def report(rating="down", when=24, **more):
    return dict({"rating": rating, "question": "how much notice",
                 "comment": "[Out of date] it is nine", "plant": "kokomo",
                 "answer": "The answer. " * 60, "createdAt": datetime(
                     2026, 12, when, 3, tzinfo=timezone.utc)}, **more)


def run(reports, *argv):
    said = []
    code = read_feedback.main(list(argv), reports, said.append)
    return code, "\n".join(said)


def test_it_lists_what_is_waiting_newest_first():
    code, said = run(Reports(
        AbCd1=report(when=20, question="older"), EfGh2=report(),
        IjKl3=report("up"), MnOp4=report(handled=True, question="old news")))
    assert code == 0
    assert "2 to look at, 1 dealt with, 1 said it helped" in said
    assert said.index("efgh") < said.index("abcd") and "older" in said
    # 3am in Greenwich is still the night before in the plant.
    assert "efgh   Dec 23   kokomo" in said
    assert "[Out of date] it is nine" in said and "old news" not in said
    assert " ..." in said and "ijkl" not in said
    assert max(map(len, said.splitlines())) <= 60


def test_all_brings_back_the_ones_dealt_with():
    assert "(dealt with)" in run(Reports(MnOp4=report(handled=True)),
                                 "--all")[1]


def test_one_report_is_shown_whole_and_any_case_finds_it():
    reports = Reports(AbCd1=report(), EfGh2=report())
    for name in ("abcd", "ABCD1", "AbCd"):
        code, said = run(reports, name)
        # Joined back up first: the wrapping splits the phrase it counts.
        assert code == 0 and " ".join(said.split()).count("The answer.") == 60
        assert "efgh" not in said


def test_done_marks_only_that_one():
    reports = Reports(AbCd1=report(), EfGh2=report())
    assert run(reports, "done", "abcd")[0] == 0
    assert reports.docs["AbCd1"]["handled"] is True
    assert "handled" not in reports.docs["EfGh2"]
    assert "1 to look at, 1 dealt with" in run(reports)[1]


def test_a_name_that_is_not_one_report_changes_nothing():
    reports = Reports(AbCd1=report(), AbCd2=report())
    # Four letters would not tell these apart, so five are offered.
    assert "abcd1" in run(reports)[1] and "abcd2" in run(reports)[1]
    for name in ("abcd", "zzzz"):
        assert run(reports, "done", name)[0] == 1
    assert run(reports, "done")[0] == 2 and run(reports, "a", "b")[0] == 2
    assert not any("handled" in d for d in reports.docs.values())


def test_no_reports_and_half_a_report():
    assert "0 to look at" in run(Reports())[1]
    code, said = run(Reports(AbCd1={"rating": "down"}))
    assert code == 0 and "no date" in said and "nothing more" in said


def test_a_members_text_cannot_drive_the_terminal():
    said = run(Reports(AbCd1=report(
        question="\x1b[2Jhi\x07", comment="\x1b]0;x\x07", plant="\x1b[31m",
        answer="a\rb")), "abcd")[1]
    assert not any(c in said for c in "\x1b\x07\r")


def test_reports_never_reach_a_log_file():
    check = (Path(__file__).resolve().parent.parent / "check").read_text()
    mode = check.index('"feedback" ]; then')
    assert mode < check.index("LOG=") and "exec python3 -u read_feedback.py" in (
        check[mode:check.index("LOG=")])
