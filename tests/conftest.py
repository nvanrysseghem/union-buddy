"""Put main.py back the way each test found it.

load_main() hands back the cached module, so `main.retrieve = explode`
inside a test is permanent. On 16 December one such line left retrieval
raising for every test that ran after it, and the symptom was a brand
new test failing in the suite while passing on its own -- which reads
as a bug in the new test, and cost an hour before anyone looked here.

Three more were leaking when this was written: an embed stub at two
places and a condense stub that quietly replaced the /chat path's
condense for the rest of the run. Restoring at each call site works
until someone forgets, so it is done here for every test instead.

Only the seams tests actually stub. Everything else main.py holds --
counters, caches, config -- is left alone, because a fixture that
reset those would hide real coupling rather than the accidental kind.
"""
import pytest

from harness import load_main

SEAMS = (
    "embed", "nearest", "retrieve", "condense", "generate_answer",
    "follow_references", "read_index", "restore_tables", "apply_floor",
    "db", "openai",
)


@pytest.fixture(autouse=True)
def _restore_main_seams():
    main = load_main()
    saved = {name: getattr(main, name)
             for name in SEAMS if hasattr(main, name)}
    try:
        yield
    finally:
        for name, value in saved.items():
            setattr(main, name, value)
