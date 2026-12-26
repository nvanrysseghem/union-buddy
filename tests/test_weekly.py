"""./weekly, with every command it calls replaced by one that only talks."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
QUIET = {
    "PULLED": "", "PULL_FAILS": "", "FETCH_FAILS": "", "DAY": "20",
    "WAITING": "Nothing is waiting for review.",
    "REPORTS": "\n  0 to look at, 3 dealt with, 5 said it helped",
    "USAGE": "running usage.py - full output in x\n  Questions   12",
    "CHECK_FAILS": ""}
STUBS = {
    "git": '''
case "$1" in
  rev-parse) if [ -e pulled ] && [ -n "$PULLED" ]; then echo new; else echo old; fi ;;
  pull) touch pulled; [ -z "$PULL_FAILS" ] ;;
  log) echo "  $PULLED" ;;
esac''',
    "python3": '''
echo "$*" >> calls
case "$2" in
  fetch) echo "No drafts waiting."; [ -z "$FETCH_FAILS" ] ;;
  approve) echo "$WAITING" ;;
esac''',
    "date": 'echo "$DAY"'}


@pytest.fixture
def weekly(tmp_path):
    shutil.copy(ROOT / "weekly", tmp_path)
    (tmp_path / "bin").mkdir()
    for name, body in STUBS.items():
        f = tmp_path / "bin" / name
        f.write_text("#!/bin/bash\n" + body)
        f.chmod(0o755)
    check = tmp_path / "check"
    check.write_text('''#!/bin/bash
echo "check $*" >> calls
[ "$1" = feedback ] && echo "$REPORTS" || echo "$USAGE"
[ -z "$CHECK_FAILS" ]''')
    check.chmod(0o755)

    def run(**changes):
        got = subprocess.run(
            ["./weekly"], cwd=tmp_path, capture_output=True, text=True,
            env={**os.environ, **QUIET, **changes,
                 "PATH": f"{tmp_path}/bin:{os.environ['PATH']}"})
        said = got.stdout
        return said, said.split("Left for you to do")[1], (
            tmp_path / "calls").read_text().splitlines()
    return run


def test_a_quiet_week_asks_for_nothing(weekly):
    said, left, calls = weekly()
    assert "Nothing. See you next week." in left
    assert "Questions   12" in said and "full output in" not in said
    # Everything the README's weekly list has, and nothing that publishes.
    assert calls == ["draft_episode.py fetch", "draft_episode.py approve",
                     "check feedback", "check usage 7", "check backups"]


def test_what_is_waiting_is_said_at_the_end(weekly):
    _, left, _ = weekly(PULLED="A new page",
                        WAITING="Drafts waiting for review:\n\n  abc  Title",
                        REPORTS="\n  10 to look at, 0 dealt with")
    assert "./deploy" in left and "approve <id>" in left
    assert "reports in part 3" in left and "Nothing" not in left


def test_one_thing_failing_does_not_stop_the_rest(weekly):
    said, left, calls = weekly(PULL_FAILS="1", FETCH_FAILS="1",
                               CHECK_FAILS="1")
    assert len(calls) == 5
    for part in "12345":
        assert f"what part {part} says" in left


@pytest.mark.parametrize("day,monthly", [("1", True), ("7", True),
                                         ("8", False), ("31", False)])
def test_the_first_week_has_the_monthly_checks(weekly, day, monthly):
    assert ("./check phrasing" in weekly(DAY=day)[1]) == monthly


def test_the_phrases_it_listens_for_are_still_said():
    assert "Nothing is waiting" in (ROOT / "draft_episode.py").read_text()
    assert 'out(f"\\n  {len(waiting)} to look at' in (
        ROOT / "read_feedback.py").read_text()
    assert os.access(ROOT / "weekly", os.X_OK)
