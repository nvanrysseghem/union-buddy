"""Checks on draft_episode.py: drafting, reviewing and publishing summaries.

No YouTube, no OpenAI and no Firestore; every one of them is a stand-in.
"""
import json
import sys

from harness import ROOT


# ---------------------------------------------------------------------
# draft_episode.py: the editing pass
#
# Added 19 December, after the three episodes on file turned out to be
# padded to exactly fifteen points each -- 45 windows, 45 sets of three,
# the old prompt's "at most 3" read as a quota every single time.
#
# The windows each see ten minutes. This pass is the first thing in the
# script that sees the episode, which makes it the only place repetition
# can be removed, and also the only place something could be invented.
# These tests are mostly about the second half of that.
# ---------------------------------------------------------------------

def load_drafter():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "draft_episode", str(ROOT / "draft_episode.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_complete(drafter, payload=None, boom=None):
    """Stand in for the model. Returns payload, or raises boom."""
    import json as _json

    def complete(_messages):
        if boom:
            raise boom
        content = _json.dumps(payload)

        class R:
            choices = [type("C", (), {"message": type(
                "M", (), {"content": content})()})()]
        return R()
    drafter.complete = complete
    return drafter


WINDOWED = [
    {"at": "1:42", "point": "The plant is idled for one week."},
    {"at": "7:14", "point": "The committee is talking to management."},
    {"at": "8:46", "point": "A speaker thanked the volunteers."},
    {"at": "11:49", "point": "Michael Spencer [CHECK] asked about the shift."},
]


def test_a_point_from_a_timestamp_no_window_reported_is_dropped():
    """The fabrication guard.

    This pass is handed text and asked to choose, and a model asked to
    choose will sometimes improve a sentence into one the recording
    does not support. An invented point cannot carry a real timestamp,
    so the timestamps are the cheap way to catch it.
    """
    d = load_drafter()
    fake_complete(d, {"bullets": [
        {"at": "1:42", "point": "The plant is idled for one week."},
        {"at": "33:00", "point": "A second shift is being added."}]})
    out = d.distil(WINDOWED, ["downtime"], "Plant Conditions")[0]
    assert [b["at"] for b in out] == ["1:42"]
    assert "second shift" not in " ".join(b["point"] for b in out)


def test_an_edit_that_drops_a_check_marker_keeps_the_original_wording():
    """The marker guard.

    "Michael Spencer [CHECK] asked about the shift" tidied into
    "Michael Spencer asked about the shift" is the exact edit that
    publishes a machine's guess at a name as a fact, with nothing left
    to tell the reviewer to listen for it.
    """
    d = load_drafter()
    fake_complete(d, {"bullets": [
        {"at": "11:49", "point": "Michael Spencer asked about the shift."}]})
    out = d.distil(WINDOWED, ["downtime"], "Plant Conditions")[0]
    assert out[0]["point"] == "Michael Spencer [CHECK] asked about the shift."


def test_an_edit_that_keeps_the_marker_may_still_shorten():
    d = load_drafter()
    fake_complete(d, {"bullets": [
        {"at": "11:49", "point": "Michael Spencer [CHECK] asked the manager "
                                 "about the shift."}]})
    out = d.distil(WINDOWED, ["downtime"], "Plant Conditions")[0]
    assert out[0]["point"].endswith("about the shift.")
    assert "the manager" in out[0]["point"]


def test_the_draft_survives_the_editor_failing():
    """A drafting run must not lose its work because one call broke."""
    d = load_drafter()
    fake_complete(d, boom=RuntimeError("503"))
    out = d.distil(WINDOWED, ["downtime"], "Plant Conditions")[0]
    assert out == WINDOWED


def test_an_editor_that_returns_nothing_usable_is_ignored():
    """Better fifteen padded points than none at all."""
    d = load_drafter()
    fake_complete(d, {"bullets": [{"at": "99:99", "point": "Invented."}]})
    assert d.distil(WINDOWED, ["downtime"], "Plant Conditions")[0] == WINDOWED


def test_the_kept_points_come_back_in_time_order():
    d = load_drafter()
    fake_complete(d, {"bullets": [
        {"at": "11:49", "point": "Michael Spencer [CHECK] asked."},
        {"at": "1:42", "point": "The plant is idled for one week.",
         "key": True}]})
    out = d.distil(WINDOWED, ["downtime"], "Plant Conditions")[0]
    assert [b["at"] for b in out] == ["1:42", "11:49"]
    assert out[0].get("key") is True
    assert "key" not in out[1]


def test_one_point_is_left_alone():
    """Nothing to dedupe, nothing to rank, no reason to spend a call."""
    d = load_drafter()
    called = []
    d.complete = lambda m: called.append(m)
    one = [{"at": "1:42", "point": "The plant is idled."}]
    assert d.distil(one, ["downtime"], "x") == (one, ["downtime"])
    assert not called


def test_a_model_that_refuses_a_temperature_still_drafts():
    """Pinning is worth having and not worth dying for."""
    d = load_drafter()
    tries = []

    class FakeOpenAI:
        class chat:
            class completions:
                @staticmethod
                def create(**kw):
                    tries.append(kw)
                    if "temperature" in kw:
                        raise ValueError(
                            "Unsupported value: 'temperature' is not "
                            "supported with this model")

                    class R:
                        choices = [type("C", (), {"message": type(
                            "M", (), {"content": "{}"})()})()]
                    return R()
    sys.modules["openai"] = FakeOpenAI
    try:
        d.complete([{"role": "user", "content": "x"}])
        assert len(tries) == 2, tries
        assert "temperature" in tries[0] and "temperature" not in tries[1]
        # and the next call must not pay for the same rejection again
        d.complete([{"role": "user", "content": "y"}])
        assert len(tries) == 3 and "temperature" not in tries[2]
    finally:
        sys.modules.pop("openai", None)


def test_a_real_error_is_not_swallowed_as_a_temperature_problem():
    d = load_drafter()
    d._no_temperature = False

    class FakeOpenAI:
        class chat:
            class completions:
                @staticmethod
                def create(**kw):
                    raise RuntimeError("the model is gone")
    sys.modules["openai"] = FakeOpenAI
    try:
        try:
            d.complete([{"role": "user", "content": "x"}])
        except RuntimeError as e:
            assert "gone" in str(e)
        else:
            raise AssertionError("a real failure was swallowed")
    finally:
        sys.modules.pop("openai", None)


def test_the_editor_merges_the_windows_topics():
    """Thirteen topics for one episode, because each window named its
    own without seeing the others. Topics are how a member finds an
    episode by subject, and a list that long is not findable."""
    d = load_drafter()
    many = ["one-week plant downtime", "work plan during downtime",
            "shift and manpower changes", "plants going idle",
            "bathrooms and hallway cleanup", "FMA layoff release"]
    fake_complete(d, {"bullets": [
        {"at": "1:42", "point": "The plant is idled for one week."},
        {"at": "7:14", "point": "The committee is talking to management."}],
        "topics": ["downtime", "manpower", "plant conditions"]})
    _, topics = d.distil(WINDOWED, many, "Plant Conditions")
    assert topics == ["downtime", "manpower", "plant conditions"]


def test_the_windows_topics_survive_an_editor_that_returns_none():
    d = load_drafter()
    fake_complete(d, {"bullets": [
        {"at": "1:42", "point": "The plant is idled for one week."},
        {"at": "7:14", "point": "The committee is talking to management."}]})
    _, topics = d.distil(WINDOWED, ["downtime"], "x")
    assert topics == ["downtime"]


def test_a_substitution_that_changed_nothing_is_not_shown():
    """Nine of thirteen entries were "Dan -> Dan". A reviewer skims a
    list like that instead of reading it, and the two that matter are
    somewhere inside."""
    d = load_drafter()
    entry = {"resolved": [
        {"heard": "Dan", "wrote": "Dan", "listed": False},
        {"heard": "Mr. Mims", "wrote": "Mr. Mims", "listed": False},
        {"heard": "international", "wrote": "International", "listed": False},
        {"heard": "Princess", "wrote": "Princess [CHECK]", "listed": False},
        {"heard": "Jabbron", "wrote": "Jebraun Wilson", "listed": True},
        {"heard": "Stalantis", "wrote": "Stellantis", "listed": False},
    ]}
    kept = [r["heard"] for r in d.substitutions(entry)]
    assert kept == ["Jabbron", "Stalantis"], kept


def test_redrafting_an_approved_episode_is_refused(tmp_path, monkeypatch):
    """An hour of review, gone to a command that looks like a fetch.

    draft replaces the entry outright. On an approved episode that
    throws away the corrections, the cleared [CHECK] markers, and the
    episode's visibility to members -- and nothing about typing
    'draft <id>' suggests any of that.
    """
    d = load_drafter()
    out = tmp_path / "podcast.json"
    out.write_text(json.dumps({"episodes": [
        {"id": "approved123", "title": "October", "reviewed": True,
         "bullets": [{"at": "1:00", "point": "A checked point."}]},
        {"id": "draft000000", "title": "Draft", "reviewed": False,
         "bullets": []}]}))
    monkeypatch.setattr(d, "OUT", out)

    code = None
    try:
        d.main(["draft", "approved123"])
    except SystemExit as e:
        code = e.code
    assert isinstance(code, str) and "already approved" in code
    assert "--force" in code

    # An unreviewed draft is replaced without ceremony, as before.
    # Stubbed rather than allowed to run: the first version of this let
    # it fall through to a real transcript fetch, which made the suite
    # reach out to youtube.com and take eight seconds to do it.
    reached = []

    def stop(_video_id):
        reached.append(True)
        raise RuntimeError("got past the guard")
    monkeypatch.setattr(d, "transcript", stop)
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    try:
        d.main(["draft", "draft000000", "--title", "Draft",
                "--published", "2026-12-19"])
    except RuntimeError:
        pass
    assert reached, "an unreviewed draft should not be refused"


def test_a_first_name_two_people_share_is_called_out_as_ambiguous():
    """"Mike" is not a garbled name the roster can repair.

    One episode said it twice and meant the President the first time
    and the Division 6 committeeman the second. Aliasing the bare form
    to either would make every later "Mike" come out as that person
    with the [CHECK] removed -- a wrong attribution printed as fact.
    """
    d = load_drafter()
    people = [
        {"name": "Michael Spencer", "role": "President",
         "aliases": ["Mike Spencer"]},
        {"name": "Mike Hudson", "role": "Committeeman, Division 6"},
        {"name": "Michael Suchota", "aliases": ["Mike Suchota"]},
        {"name": "Latiska Hearn", "role": "Attendance counselor"},
    ]
    shared = d.shared_first_names(people)
    assert set(shared) == {"mike", "michael"}, shared
    assert shared["mike"] == ["Michael Spencer", "Michael Suchota",
                              "Mike Hudson"]
    # Someone whose first name is their own is not an ambiguity.
    assert "latiska" not in shared

    block = d.ambiguous_block(people)
    assert "Mike" in block and "Mike Hudson" in block
    assert "[CHECK]" in block
    assert "Latiska" not in block


def test_a_roster_with_no_shared_first_names_adds_nothing():
    """The block is sent with every window; an empty one is noise."""
    d = load_drafter()
    people = [{"name": "Latiska Hearn"}, {"name": "Mecia Reed"}]
    assert d.shared_first_names(people) == {}
    assert d.ambiguous_block(people) == ""


def test_the_ambiguity_block_reaches_the_model():
    """Wiring: computed and never sent is the same as not computed."""
    d = load_drafter()
    sent = []
    d.complete = lambda messages: sent.append(messages) or _FakeRsp()
    d.transcript = lambda _v: ([{"start": 0.0, "text": "Mike said hello."}],
                               "automatic")
    d.roster = lambda which="people": (
        [{"name": "Michael Spencer", "aliases": ["Mike Spencer"]},
         {"name": "Mike Hudson"}] if which == "people" else [])
    import os as _os
    _os.environ["OPENAI_API_KEY"] = "x"
    d.draft("vvvvvvvvvvv", "Plant Conditions", "2026-12-18")
    assert sent, "no window was sent"
    asked = sent[0][1]["content"]
    assert "MORE THAN ONE PERSON" in asked
    assert "Mike Hudson" in asked


class _FakeRsp:
    choices = [type("C", (), {"message": type(
        "M", (), {"content": '{"bullets": [], "topics": [], '
                             '"resolved": []}'})()})()]


def test_approving_tidies_what_removing_a_marker_left_behind():
    """"a deep clean of the bathrooms ." reached members on 19 December.

    Deleting "[CHECK]" by hand leaves the space it sat in. The reviewer
    is listening to a recording, not proofreading, and this is the last
    place the text is touched before anyone reads it.
    """
    d = load_drafter()
    import tempfile
    from pathlib import Path as _P
    with tempfile.TemporaryDirectory() as tmp:
        out = _P(tmp) / "podcast.json"
        out.write_text(json.dumps({"episodes": [{
            "id": "tidytidytid", "title": "T", "published": "2026-12-19",
            "reviewed": False, "bullets": [
                {"at": "1:00", "point": "A deep clean of the bathrooms ."},
                {"at": "2:00", "point": "Two  spaces mid sentence."},
                {"at": "3:00", "point": "  Leading and trailing  "}]}]}))
        d.OUT = out
        d.publish = lambda _vid="": 0      # Firestore is its own test
        assert d.approve("tidytidytid") == 0
        got = [b["point"] for b in
               json.loads(out.read_text())["episodes"][0]["bullets"]]
    assert got == ["A deep clean of the bathrooms.",
                   "Two spaces mid sentence.",
                   "Leading and trailing"], got


def test_a_known_misspelling_is_corrected_in_code_not_by_asking():
    """"Misha Reed" went live on 19 December.

    A UAW EAP representative -- the person a member in crisis is told
    to call -- under a name that does not exist. The roster already
    listed "Misha Reed" as a known mis-spelling of Mecia Reed, and the
    prompt says a listed form is corrected silently and left unmarked,
    so nothing flagged it and the review had no reason to look.

    A listed alias is an exact-match lookup over a table the Local
    maintains. There is no judgement in it, so the model does not get
    to decline it.
    """
    d = load_drafter()
    people = [
        {"name": "Mecia Reed", "role": "UAW EAP Representative",
         "aliases": ["Misha Reed", "Mesha Reed"]},
        {"name": "Keely Bell", "aliases": ["Key Bell"]},
    ]
    bullets = [
        {"at": "42:56", "point": "Keely Bell and Misha Reed gave their "
                                 "contact numbers."},
        {"at": "01:13", "point": "Key Bell is confidential."},
        {"at": "02:00", "point": "Nothing to fix here."},
    ]
    fixed = d.apply_roster(bullets, people)
    assert bullets[0]["point"] == ("Keely Bell and Mecia Reed gave their "
                                   "contact numbers.")
    assert bullets[1]["point"] == "Keely Bell is confidential."
    assert bullets[2]["point"] == "Nothing to fix here."
    assert ("Misha Reed", "Mecia Reed") in fixed
    assert ("Key Bell", "Keely Bell") in fixed


def test_the_correction_is_case_insensitive_and_whole_word():
    d = load_drafter()
    people = [{"name": "Mecia Reed", "aliases": ["Misha Reed"]},
              {"name": "Dan Oakes", "aliases": ["Dan"]}]
    bullets = [
        {"at": "1:00", "point": "misha reed spoke."},
        # A word that merely contains an alias must survive untouched.
        {"at": "2:00", "point": "The danger was discussed by Dandridge."},
    ]
    d.apply_roster(bullets, people)
    assert bullets[0]["point"] == "Mecia Reed spoke."
    assert bullets[1]["point"] == "The danger was discussed by Dandridge."


def test_an_alias_equal_to_the_name_is_not_a_substitution():
    d = load_drafter()
    people = [{"name": "Mike Hudson", "aliases": ["mike hudson"]}]
    bullets = [{"at": "1:00", "point": "Mike Hudson spoke."}]
    assert d.apply_roster(bullets, people) == []
    assert bullets[0]["point"] == "Mike Hudson spoke."


def test_draft_applies_the_roster_before_writing_the_entry():
    """The function existing is not the same as it running."""
    d = load_drafter()
    d.complete = lambda messages: _RosterRsp()
    d.transcript = lambda _v: ([{"start": 0.0, "text": "x"}], "automatic")
    d.roster = lambda which="people": (
        [{"name": "Mecia Reed", "aliases": ["Misha Reed"]}]
        if which == "people" else [])
    import os as _os
    _os.environ["OPENAI_API_KEY"] = "x"
    entry = d.draft("vvvvvvvvvvv", "Plant Benefits", "2026-12-17")
    said = " ".join(b["point"] for b in entry["bullets"])
    assert "Mecia Reed" in said, said
    assert "Misha Reed" not in said, said


class _RosterRsp:
    choices = [type("C", (), {"message": type("M", (), {"content": json.dumps(
        {"bullets": [{"at": "42:56",
                      "point": "Keely Bell and Misha Reed gave numbers."}],
         "topics": [], "resolved": []})})()})()]


def test_a_reference_alias_is_not_treated_as_a_misspelling():
    """The roster keeps two kinds of alias under one key.

    "Misha Reed" is a mis-heard name and swapping it in is the point.
    "the local" and "the hall" belong to the Local 1700 Hall entry so
    a mention of the hall can be given its switchboard number. Running
    the new correction over the live file caught this before a draft
    did: it would have turned "the local has opened forms for contract
    proposals" into "Local 1700 Hall has opened forms".
    """
    d = load_drafter()
    people = [
        {"name": "Local 1700 Hall", "role": "Union hall switchboard",
         "aliases": ["the hall", "the local", "the union hall"]},
        {"name": "Mecia Reed", "aliases": ["Misha Reed"]},
    ]
    bullets = [
        {"at": "18:53", "point": "2028 contract time is coming up, and the "
                                 "local has opened forms for proposals."},
        {"at": "42:56", "point": "Misha Reed gave her number."},
    ]
    fixed = d.apply_roster(bullets, people)
    assert bullets[0]["point"].endswith("the local has opened forms for "
                                        "proposals.")
    assert bullets[1]["point"] == "Mecia Reed gave her number."
    assert fixed == [("Misha Reed", "Mecia Reed")]


# ---------------------------------------------------------------------
# Drift between the working copy and what members read
#
# The deploy guard that lived here is gone with the hazard it was for:
# episodes rode inside the image, so a deploy could take an approved
# one away, and one did at 17:52 on 19 December. They live in Firestore
# now and a deploy cannot touch them.
#
# What replaced it is quieter. podcast.json is the working copy and
# Firestore is the published one, so a typo fixed in the file and never
# published leaves git recording a correction members cannot see.
# ---------------------------------------------------------------------

def test_an_approved_episode_that_was_never_published_is_reported():
    d = load_drafter()
    local = [{"id": "aaa", "title": "Plant Conditions", "reviewed": True,
              "bullets": [{"at": "1:42", "point": "Idled."}]}]
    assert d.unpublished(local, []) == [
        "Plant Conditions -- approved here, never published"]


def test_an_edit_that_never_reached_members_is_reported():
    """The typo fixed in vim and not published. Quiet, and only
    findable by noticing."""
    d = load_drafter()
    local = [{"id": "aaa", "title": "Plant Benefits", "reviewed": True,
              "bullets": [{"at": "42:56", "point": "Mecia Reed spoke."}]}]
    published = [{"id": "aaa", "title": "Plant Benefits",
                  "bullets": [{"at": "42:56", "point": "Misha Reed spoke."}]}]
    assert d.unpublished(local, published) == [
        "Plant Benefits -- edited since it was published"]


def test_matching_content_is_not_reported():
    d = load_drafter()
    one = {"id": "aaa", "title": "Plant Benefits", "reviewed": True,
           "bullets": [{"at": "0:55", "point": "Dental."}]}
    # Same words, different key order and an extra field Firestore keeps.
    there = {"bullets": [{"point": "Dental.", "at": "0:55"}],
             "title": "Plant Benefits", "id": "aaa", "published": "2026-12-17"}
    assert d.unpublished([one], [there]) == []


def test_a_draft_is_not_drift():
    """Unreviewed means unpublished on purpose; saying so is noise."""
    d = load_drafter()
    local = [{"id": "bbb", "title": "Draft", "reviewed": False,
              "bullets": [{"at": "1:00", "point": "x"}]}]
    assert d.unpublished(local, []) == []


# ---------------------------------------------------------------------
# publish: podcast.json is the working copy, Firestore is what members read
# ---------------------------------------------------------------------

class FakeStore:
    def __init__(self, boom=None):
        self.written = {}
        self.boom = boom

    def document(self, key):
        store = self

        class Doc:
            def set(self, data):
                if store.boom:
                    raise store.boom
                store.written[key] = data
        return Doc()


def _with_file(d, tmp_path, episodes):
    out = tmp_path / "podcast.json"
    out.write_text(json.dumps({"episodes": episodes}))
    d.OUT = out
    return d


def test_only_approved_episodes_are_published(tmp_path):
    """A draft in the file is not a draft in Firestore.

    Nothing unreviewed can reach members by accident because nothing
    unreviewed is sent.
    """
    d = load_drafter()
    _with_file(d, tmp_path, [
        {"id": "aaa", "title": "Approved", "reviewed": True, "bullets": []},
        {"id": "bbb", "title": "Draft", "reviewed": False, "bullets": []}])
    store = FakeStore()
    d.episode_store = lambda: store
    assert d.publish() == 0
    assert list(store.written) == ["aaa"]
    assert store.written["aaa"]["title"] == "Approved"
    # The id is the document key, not a field repeated inside it.
    assert "id" not in store.written["aaa"]


def test_publishing_one_episode_leaves_the_others_alone(tmp_path):
    d = load_drafter()
    _with_file(d, tmp_path, [
        {"id": "aaa", "title": "One", "reviewed": True, "bullets": []},
        {"id": "ccc", "title": "Two", "reviewed": True, "bullets": []}])
    store = FakeStore()
    d.episode_store = lambda: store
    assert d.publish("ccc") == 0
    assert list(store.written) == ["ccc"]


def test_publishing_something_unapproved_is_refused(tmp_path):
    d = load_drafter()
    _with_file(d, tmp_path, [
        {"id": "bbb", "title": "Draft", "reviewed": False, "bullets": []}])
    store = FakeStore()
    d.episode_store = lambda: store
    assert d.publish("bbb") == 1
    assert store.written == {}


def test_approve_says_so_when_the_file_is_updated_but_nothing_published(
        tmp_path, capsys):
    """The halfway state is real and has to be legible.

    reviewed: true in the file and nothing in Firestore means members
    still see the old version, and the only way to tell is to be told.
    """
    d = load_drafter()
    _with_file(d, tmp_path, [
        {"id": "aaa", "title": "A", "reviewed": False,
         "bullets": [{"at": "1:00", "point": "Clean."}]}])
    d.episode_store = lambda: FakeStore(boom=RuntimeError("no network"))
    code = d.approve("aaa")
    said = capsys.readouterr()
    assert code != 0
    assert "NOT published" in said.err
    assert "publish aaa" in said.err
    # ... and the file still records the approval, so retrying publishes.
    assert json.loads((tmp_path / "podcast.json").read_text())[
        "episodes"][0]["reviewed"] is True


# ---------------------------------------------------------------------
# The scheduled drafter
#
# The first thing in this project that runs with nobody watching, which
# is the whole reason its safety is one rule rather than several: it
# only drafts ids Firestore has never seen, so it can add and has no
# path by which it can replace.
# ---------------------------------------------------------------------

class AutoStore(FakeStore):
    def __init__(self, existing=None, boom=None):
        super().__init__(boom=boom)
        self.existing = existing or {}

    def stream(self):
        out = []
        for key, body in {**self.existing, **self.written}.items():
            out.append(type("D", (), {"id": key,
                                      "to_dict": lambda s, b=body: b})())
        return out


FEED = [
    {"id": "newer", "title": "Plant Conditions", "published": "2026-12-18"},
    {"id": "older", "title": "Plant Benefits", "published": "2026-12-17"},
    {"id": "known", "title": "October", "published": "2026-10-09"},
]


class FailStore:
    """The episode_failures collection: set, delete and stream."""

    def __init__(self, existing=None):
        self.rows = dict(existing or {})
        self.deleted = []

    def stream(self):
        return [type("D", (), {"id": k, "to_dict": lambda s, b=v: b})()
                for k, v in self.rows.items()]

    def document(self, key):
        store = self

        class Doc:
            def set(self, data):
                store.rows[key] = data

            def delete(self):
                store.rows.pop(key, None)
                store.deleted.append(key)
        return Doc()


def _auto(d, store, drafted=None, fails=None):
    d.episode_store = lambda: store
    d.failure_store = lambda: fails if fails is not None else FailStore()
    d.feed_episodes = lambda limit=50: list(FEED)
    calls = drafted if drafted is not None else []

    def fake_draft(vid, title, published):
        calls.append(vid)
        return {"id": vid, "title": title, "published": published,
                "reviewed": False, "bullets": [
                    {"at": "1:00", "point": f"A point [CHECK] for {title}."}],
                "topics": [], "resolved": []}
    d.draft = fake_draft
    return calls


def test_the_job_never_touches_an_episode_it_already_knows():
    """The one rule that makes it safe to run unattended.

    An id Firestore has is never drafted again, so a reviewed episode
    cannot be clobbered by a job nobody is watching.
    """
    d = load_drafter()
    store = AutoStore(existing={"known": {"title": "October",
                                          "reviewed": True}})
    drafted = _auto(d, store)
    d.AUTO_MAX = 10
    assert d.auto() == 0
    assert "known" not in drafted
    assert set(drafted) == {"newer", "older"}
    assert store.written["known"] if "known" in store.written else True
    assert "known" not in store.written


def test_everything_the_job_writes_is_invisible():
    """A machine summary naming people members will ring is not
    something to publish while nobody is looking.

    draft() is made to hand back reviewed: true here, which it never
    does in life. The first version of this test let the fake return
    false and so proved nothing: deleting the line in auto() that
    forces it left the test green. A fixture must not do the code's
    job for it.
    """
    d = load_drafter()
    store = AutoStore()
    _auto(d, store)

    was = d.draft

    def eager(vid, title, published):
        entry = was(vid, title, published)
        entry["reviewed"] = True
        return entry
    d.draft = eager
    d.AUTO_MAX = 10
    d.auto()

    assert store.written
    for body in store.written.values():
        assert body.get("reviewed") is False


def test_a_backlog_is_taken_oldest_first_and_a_few_at_a_time():
    """Twelve episodes nobody has summarised arrive at the speed a
    person can review them, not as twelve drafts and a bill."""
    d = load_drafter()
    store = AutoStore()
    drafted = _auto(d, store)
    d.AUTO_MAX = 1
    d.auto()
    assert drafted == ["known"], drafted          # oldest of the three


def test_one_unusable_episode_does_not_stop_the_others():
    """A livestream with no captions must not strand the backlog."""
    d = load_drafter()
    store = AutoStore()
    _auto(d, store)
    d.AUTO_MAX = 10
    good = []

    def picky(vid, title, published):
        if vid == "known":
            raise RuntimeError("no transcript")
        good.append(vid)
        return {"id": vid, "title": title, "published": published,
                "reviewed": False, "bullets": [], "topics": [],
                "resolved": []}
    d.draft = picky
    assert d.auto() == 0
    assert set(good) == {"newer", "older"}


def test_a_hopeless_episode_at_the_front_does_not_stall_the_queue():
    """The budget counts drafts that worked, not attempts.

    Found in life, on the first unattended run. The Pi woke with
    AUTO_MAX 1, the oldest unsummarised episode had captions turned
    off, and the job drafted nothing -- and would have done the same
    thing every six hours forever, because the queue was sliced before
    anything was tried.

    The test above it missed this for a week by setting AUTO_MAX to
    10, a budget wider than the whole feed, so the slice never bit. A
    test can be true and still never visit the case that matters.
    """
    d = load_drafter()
    store = AutoStore()
    _auto(d, store)
    d.AUTO_MAX = 1
    good = []

    def picky(vid, title, published):
        if vid == "known":                      # the oldest, tried first
            raise RuntimeError("TranscriptsDisabled: no captions")
        good.append(vid)
        return {"id": vid, "title": title, "published": published,
                "reviewed": False, "bullets": [], "topics": [],
                "resolved": []}
    d.draft = picky

    assert d.auto() == 0
    assert good == ["older"], good               # moved past the bad one
    assert list(store.written) == ["older"]


def test_an_episode_that_keeps_failing_is_set_aside():
    """An episode with no captions is not a transient fault.

    Retrying it every wake forever makes the log noise, and a real new
    failure invisible inside it.
    """
    d = load_drafter()
    store = AutoStore()
    fails = FailStore({"known": {"tries": 3, "reason": "TranscriptsDisabled"}})
    _auto(d, store, fails=fails)
    d.AUTO_MAX = 10
    d.FAIL_TRIES = 3
    tried = []
    was = d.draft

    def watch(vid, title, published):
        tried.append(vid)
        return was(vid, title, published)
    d.draft = watch

    assert d.auto() == 0
    assert "known" not in tried, tried
    assert set(tried) == {"newer", "older"}


class TranscriptsDisabled(Exception):
    """Named as the library names it; the job goes by the name."""


class RequestBlocked(Exception):
    pass


def _failing(d, error, today="2027-01-31"):
    """Run the job with every draft raising error."""
    import datetime
    fails = FailStore()
    _auto(d, AutoStore(), fails=fails)
    d.AUTO_MAX = 10
    d.today = lambda: datetime.date.fromisoformat(today)
    tried = []

    def boom(vid, title, published):
        tried.append(vid)
        raise error
    d.draft = boom
    assert d.auto() == 1
    return fails, tried


def test_a_failure_is_counted_so_it_can_eventually_be_set_aside(capsys):
    fails, _ = _failing(load_drafter(), TranscriptsDisabled(
        "\nCould not retrieve a transcript for the video"))
    assert {k: v["tries"] for k, v in fails.rows.items()} == {
        "known": 1, "older": 1, "newer": 1}
    # The library's message opens with a blank line; the reason must not.
    assert "Could not retrieve" in fails.rows["known"]["reason"]


def test_an_outage_is_not_held_against_the_episodes():
    """Three bad wakes is eighteen hours. Counting them set aside every
    episode the job touched while the model was down."""
    fails, tried = _failing(load_drafter(), RuntimeError("model is down"))
    assert len(tried) == 3
    assert fails.rows == {}


def test_being_blocked_stops_the_wake_and_blames_nobody():
    fails, tried = _failing(load_drafter(), RequestBlocked("your IP"))
    assert len(tried) == 1, tried
    assert fails.rows == {}


def test_a_new_upload_is_given_time_to_get_its_captions():
    """Before YouTube writes them, a new episode looks exactly like one
    with captions turned off, and three strikes takes under a day."""
    fails, _ = _failing(load_drafter(), TranscriptsDisabled("none"),
                        today="2026-12-20")
    assert set(fails.rows) == {"known"}         # October; not the new two


def test_a_draft_that_works_clears_the_failure_record():
    """Whatever was wrong with it is over; the count must not persist
    and set aside an episode that now drafts fine."""
    d = load_drafter()
    store = AutoStore()
    fails = FailStore({"known": {"tries": 2, "reason": "a bad night"}})
    _auto(d, store, fails=fails)
    d.AUTO_MAX = 10
    d.FAIL_TRIES = 3

    assert d.auto() == 0
    assert "known" in store.written
    assert "known" not in fails.rows
    assert "known" in fails.deleted


def test_retry_parked_tries_the_set_aside_ones_again():
    """Captions can be turned on later. Setting an episode aside is a
    default, not a verdict."""
    d = load_drafter()
    store = AutoStore()
    fails = FailStore({"known": {"tries": 9, "reason": "TranscriptsDisabled"}})
    _auto(d, store, fails=fails)
    d.AUTO_MAX = 10
    d.FAIL_TRIES = 3

    assert d.auto(retry_parked=True) == 0
    assert "known" in store.written


def test_attempts_are_capped_so_a_bad_night_is_not_a_bill():
    """AUTO_MAX counting successes is what unstalls the queue; without
    a separate ceiling on attempts, a wake where every draft fails
    after the model has been paid would walk the entire backlog."""
    d = load_drafter()
    store = AutoStore()
    _auto(d, store)
    d.AUTO_MAX = 10
    d.AUTO_TRIES = 2
    d.FAIL_TRIES = 99
    tried = []

    def picky(vid, title, published):
        tried.append(vid)
        raise RuntimeError("the model is down")
    d.draft = picky

    assert d.auto() == 1
    assert len(tried) == 2, tried


def test_nothing_new_is_not_a_failure():
    d = load_drafter()
    store = AutoStore(existing={e["id"]: {} for e in FEED})
    _auto(d, store)
    assert d.auto() == 0


def test_fetch_brings_drafts_down_for_review(tmp_path):
    d = load_drafter()
    out = tmp_path / "podcast.json"
    out.write_text(json.dumps({"episodes": [
        {"id": "known", "title": "October", "reviewed": True,
         "published": "2026-10-09", "bullets": []}]}))
    d.OUT = out
    d.episode_store = lambda: AutoStore(existing={
        "known": {"title": "October", "reviewed": True},
        "fresh": {"title": "Plant Conditions", "published": "2026-12-18",
                  "reviewed": False,
                  "bullets": [{"at": "1:00", "point": "A [CHECK] point."}]},
    })
    assert d.fetch() == 0
    got = json.loads(out.read_text())["episodes"]
    assert [e["id"] for e in got] == ["fresh", "known"]   # newest first
    assert got[0]["reviewed"] is False


def test_fetch_does_not_disturb_what_is_already_in_the_file(tmp_path):
    """Half-finished review in the file must survive a fetch."""
    d = load_drafter()
    out = tmp_path / "podcast.json"
    out.write_text(json.dumps({"episodes": [
        {"id": "fresh", "title": "Plant Conditions", "reviewed": False,
         "published": "2026-12-18",
         "bullets": [{"at": "1:00", "point": "Half corrected."}]}]}))
    d.OUT = out
    d.episode_store = lambda: AutoStore(existing={
        "fresh": {"title": "Plant Conditions", "published": "2026-12-18",
                  "reviewed": False,
                  "bullets": [{"at": "1:00", "point": "A [CHECK] point."}]}})
    assert d.fetch() == 0
    got = json.loads(out.read_text())["episodes"]
    assert len(got) == 1
    assert got[0]["bullets"][0]["point"] == "Half corrected."


def _back_catalogue(d, tmp_path):
    """October approved; one draft older than it and one newer."""
    store = AutoStore({
        "known": {"published": "2026-10-09", "reviewed": True},
        "picnic": {"published": "2026-06-01", "reviewed": False},
        "newer": {"published": "2026-12-18", "reviewed": False}})
    _auto(d, store)
    _with_file(d, tmp_path, [])
    return store


def test_fetch_leaves_the_back_catalogue_where_it_is(tmp_path):
    d = load_drafter()
    _back_catalogue(d, tmp_path)
    assert d.fetch() == 0
    got = [e["id"] for e in json.loads(d.OUT.read_text())["episodes"]]
    assert got == ["newer"]
    assert d.fetch(everything=True) == 0
    got = [e["id"] for e in json.loads(d.OUT.read_text())["episodes"]]
    assert got == ["newer", "picnic"]


def test_the_job_does_not_draft_the_back_catalogue(tmp_path):
    d = load_drafter()
    store = _back_catalogue(d, tmp_path)
    d.AUTO_MAX = 10
    d.feed_episodes = lambda limit=50: FEED + [
        {"id": "april", "title": "Old", "published": "2026-04-21"}]
    assert d.auto() == 0
    assert set(store.written) == {"older"}      # 17 December, unseen


def test_with_nothing_approved_nothing_is_too_old():
    d = load_drafter()
    assert not d.too_old("2020-01-01", [{"published": "2026-10-09"}])
    live = [{"published": "2026-10-09", "reviewed": True}]
    assert d.too_old("2026-10-08", live)
    assert not d.too_old("2026-10-09", live)
    assert not d.too_old(None, live)


# ---------------------------------------------------------------------
# Found by the 22 December cleanup
# ---------------------------------------------------------------------

def test_every_kind_of_link_names_the_same_episode():
    d = load_drafter()
    vid = "MMr8mHYnLVo"
    for link in (vid, f"https://youtu.be/{vid}", f"https://youtu.be/{vid}?si=x",
                 f"https://www.youtube.com/watch?v={vid}&t=90s",
                 f"https://www.youtube.com/live/{vid}?feature=share"):
        assert d.video_id_of(link) == vid, link


def test_a_share_link_cannot_redraft_over_an_approved_episode(tmp_path):
    """The guard read everything after "=", so the link YouTube's own
    Share button gives walked straight past it."""
    d = load_drafter()
    _with_file(d, tmp_path, [{"id": "MMr8mHYnLVo", "reviewed": True,
                              "title": "Plant Conditions", "bullets": []}])

    def boom(*_a):
        raise AssertionError("it went on to draft over an approved episode")
    d.draft = boom
    try:
        d.main(["draft", "https://youtu.be/MMr8mHYnLVo?si=AbC123",
                "--title", "t", "--published", "2026-12-18"])
    except SystemExit as e:
        assert "already approved" in str(e)
    else:
        raise AssertionError("the guard let it through")
