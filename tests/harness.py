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
    os.environ.setdefault("OPENAI_API_KEY", "sk-test")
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

    def add(self, data):
        self.added.append(data)
        return (None, None)

    def select(self, _fields):
        return self

    def limit(self, _n):
        return self

    def stream(self):
        return [FakeDoc(i, d) for i, d in self.docs.items()]

    def document(self, doc_id):
        doc = self.docs.get(doc_id)
        return types.SimpleNamespace(
            get=lambda: FakeDoc(doc_id, doc) if doc
            else types.SimpleNamespace(exists=False))

    def find_nearest(self, **_kw):
        return types.SimpleNamespace(
            get=lambda: [FakeDoc(f"n{i}", c)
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
