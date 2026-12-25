"""Stubs for testing main.py without Firestore or OpenAI.

Every fake signature lives here, once. The throwaway versions of this that
sat in /tmp went stale three times in one evening -- main.generate_answer
grew a `books` argument, then a `history` one, and each time the suite
failed in a way that looked exactly like a real regression and took a few
minutes to tell apart from one. A test that breaks for the wrong reason
teaches you to distrust it.
"""
import os
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_main():
    os.environ.setdefault("PROJECT_ID", "test")
    # Set outright, not setdefault. A shell whose startup line failed to
    # fetch the key has it set and EMPTY, which setdefault leaves alone,
    # and on 22 December that blocked a deploy. Nor should a test ever
    # be holding the real one.
    os.environ["OPENAI_API_KEY"] = "sk-test"
    fake = types.ModuleType("google.cloud.firestore")
    fake.Client = lambda *a, **k: object()
    sys.modules["google.cloud.firestore"] = fake
    import google.cloud
    google.cloud.firestore = fake
    sys.path.insert(0, str(ROOT))
    import main
    return main


class FakeDoc:
    def __init__(self, doc_id, data):
        self.id, self._d, self.exists = doc_id, data, True

    def to_dict(self):
        return dict(self._d)


class FakeCollection:
    """Enough Firestore for the paths main.py actually walks."""

    def __init__(self, docs=None, nearest=None):
        self.docs = docs or {}
        self.nearest = nearest or []
        self.added = []
        self.written = []   # (doc id, data) for each set()

    def add(self, data):
        self.added.append(data)
        return (None, None)

    def select(self, _fields):
        return self

    def limit(self, _n):
        return self

    def stream(self, **_kw):
        # **_kw because the real one takes retry= and timeout=,
        # and a double that refuses an argument the real API
        # accepts turns a production fix into a red test.
        return [FakeDoc(i, d) for i, d in self.docs.items()]

    def document(self, doc_id):
        doc = self.docs.get(doc_id)
        return types.SimpleNamespace(
            get=lambda: FakeDoc(doc_id, doc) if doc
            else types.SimpleNamespace(exists=False),
            set=lambda data, **_kw: self.written.append((doc_id, data)))

    def find_nearest(self, **_kw):
        # get(**_kw) because the real one takes a timeout, and a double
        # that refuses an argument the real API accepts turns a
        # production-safety change into a red test for no reason.
        return types.SimpleNamespace(
            get=lambda **_g: [FakeDoc(f"n{i}", c)
                              for i, c in enumerate(self.nearest)])


def fake_db(collection):
    return types.SimpleNamespace(collection=lambda _name: collection)


def fake_openai(main, *, condense_reply=None, answer="An answer. _Unofficial_",
                record=None):
    """Route the two prompts main.py sends. `record` collects what was sent."""
    def create(model, messages):
        content = messages[0]["content"]
        if record is not None:
            record.setdefault("prompts", []).append(content)
        if content.startswith("A member is talking"):
            text = condense_reply or "QUESTION: unchanged\nREUSE: no"
        else:
            if record is not None:
                record["answer_prompt"] = content
            text = answer
        return types.SimpleNamespace(choices=[types.SimpleNamespace(
            message=types.SimpleNamespace(content=text))])
    main.openai.chat.completions.create = create


class Checks:
    def __init__(self, title):
        self.title, self.failed = title, 0
        print(f"\n=== {title}")

    def ok(self, label, got, want):
        passed = got == want
        self.failed += not passed
        mark = "ok  " if passed else "FAIL"
        extra = "" if passed else f"   got {got!r}, wanted {want!r}"
        print(f"  {mark} {label}{extra}")
        return passed

    def true(self, label, got):
        return self.ok(label, bool(got), True)


class FakePage:
    """Enough of a pdfplumber page to drive extract() without a real PDF.

    A fixture line that starts with spaces is an indented line, which is how
    this contract marks the first line of a paragraph.
    """

    def __init__(self, lines):
        self.lines = lines

    def extract_text(self):
        # extract() skips a page under 40 characters as blank, so pad.
        body = "\n".join(ln.strip() for ln in self.lines)
        return body + " " * max(0, 41 - len(body))

    def extract_text_lines(self):
        return [{"text": ln.strip(), "x0": 50.0 if ln.startswith(" ") else 40.0,
                 "top": 10.0 * n, "bottom": 10.0 * n + 8, "x1": 400.0}
                for n, ln in enumerate(self.lines)]

    def extract_tables(self):
        return []

    @property
    def chars(self):
        return []

    @property
    def objects(self):
        return {}

    def find_tables(self):
        return []


def fake_convert(module, pages, **kw):
    """Run the module's extract() over fixture pages. Returns its blocks."""
    import contextlib
    import types as _types

    class FakePdf:
        def __init__(self, pages):
            self.pages = pages

    @contextlib.contextmanager
    def fake_open(_path):
        yield FakePdf([FakePage(p) for p in pages])

    real_open = module.pdfplumber.open
    real_tables = module.find_tables
    module.pdfplumber = _types.SimpleNamespace(open=fake_open)
    module.find_tables = lambda page: ([], [])
    try:
        blocks, _candidates, _empty = module.extract(
            "fixture.pdf", report=False, args_page_offset=0, **kw)
        return blocks
    finally:
        module.pdfplumber = _types.SimpleNamespace(open=real_open)
        module.find_tables = real_tables


def citations_from(module, pages, source="Test Book"):
    """Run fixture pages through convert -> render -> chunk.

    Returns the citation breadcrumb of every chunk, which is what a member
    is shown. Tests the three stages together, because a heading level is
    only right or wrong once the chunker has built a path out of it.
    """
    import chunk_markdown as cm

    blocks = fake_convert(module, pages)
    md = module.render(blocks, source)
    paragraphs = list(cm.parse(md))
    chunks = cm.group(paragraphs, target_tokens=400, overlap_tokens=0)
    return [" > ".join(p for p in c["heading_path"] if p) for c in chunks]
