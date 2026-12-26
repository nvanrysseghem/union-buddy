import json
import re
import os
import sys
import time
import traceback
from collections import deque
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from flask import Flask, request, jsonify, send_from_directory
import openai
from google.api_core import exceptions as gexc
from google.api_core import retry as gretry
from google.cloud import firestore
from google.cloud.firestore_v1.vector import Vector
from google.cloud.firestore_v1.base_vector_query import DistanceMeasure

import contacts
import stub_check
import time_off
import usage

# The static site is served from this same container, so the browser calls
# /chat on its own origin and no load balancer or CORS policy is needed.
STATIC_DIR = "unionbuddy.app"

app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="")

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
COLLECTION = os.environ.get("CHUNK_COLLECTION", "chunks")

# Firestore's client default retries for 300 seconds. On 13 December the
# Cloud Shell's credentials stopped working and every call sat there for
# the full five minutes before failing; the same fault on Cloud Run
# means a member waits out the request timeout and gets an error page,
# and an instance is tied up the whole time. A member who asked a
# question about their contract would rather be told in ten seconds
# that it cannot be reached than wait five minutes to be told nothing.
#
# This applies to the _meta/embedding read and NOT to the vector
# search. Putting it on find_nearest().get() produced "504 Stream
# removed (Deadline Exceeded)" on a fifth of the eval at ten seconds
# and on a fifth again at thirty, so the duration was not the problem
# and a third guess would have been a third outage. The mechanism is
# still unexplained; what is known is that the vector search already
# survives dropped streams through nearest()'s own retry and did not
# need this, while the document read is the call that sat for five
# minutes on 13 December with nothing to stop it.
FIRESTORE_TIMEOUT = float(os.environ.get("FIRESTORE_TIMEOUT", "30"))
FEEDBACK_COLLECTION = os.environ.get("FEEDBACK_COLLECTION", "feedback")
# Long enough to act on a pattern, short enough that a member's typed
# question isn't kept forever. Needs a Firestore TTL policy on expiresAt
# for this collection; the one on messages does not cover it.
FEEDBACK_TTL_DAYS = int(os.environ.get("FEEDBACK_TTL_DAYS", "180"))
# gpt-5-mini was deprecated on 11 December 2026 and every answer went
# 500 -- retrieval found its chunks, then the answer call 404'd. Nothing
# in the service noticed: condense() catches its own failure and falls
# back to searching the question as typed, so the only outward sign was
# two eval questions quietly missing.
ANSWER_MODEL = os.environ.get("ANSWER_MODEL", "gpt-5.4-mini")
# Six, not five. On 16 December "what days off do I have available?"
# put (95) Holidays Designated at search rank 6, one place below the
# cutoff, so the holiday dates were missing from the answer -- while
# the same question with a capital W ranked it inside five and got
# them. A member should not get a different answer for the shift key.
# The cost is small because the follow budget absorbs it: at k=8 the
# same question ended up with one more chunk in context, not three,
# since more search hits leave less room for cross-references.
NEIGHBORS = int(os.environ.get("NEIGHBOR_COUNT", "6"))
# /chat is open to anyone who finds the site. Every question costs an
# embedding plus a completion, so an uncapped endpoint is somebody else's
# budget to spend. A contract question is a sentence; 1000 characters is
# generous for one and refuses a pasted book.
MAX_QUERY_CHARS = int(os.environ.get("MAX_QUERY_CHARS", "1000"))
# Long enough for the longest table there is, which is (95)'s holidays at
# 3,758. It was 2,500, which cut that list off in the middle of 2026 with
# nothing to say so; anything longer now goes out marked as cut.
MAX_EXCERPT_CHARS = int(os.environ.get("MAX_EXCERPT_CHARS", "4000"))
RATE_PER_MIN = int(os.environ.get("RATE_LIMIT_PER_MINUTE", "12"))
# The plants this serves are on Eastern time; "today" should mean their today.
PLANT_TZ = ZoneInfo(os.environ.get("PLANT_TIMEZONE", "America/Detroit"))

if not OPENAI_API_KEY:
    raise EnvironmentError("Missing required environment variable: OPENAI_API_KEY")

openai.api_key = OPENAI_API_KEY
db = firestore.Client()


def log(msg):
    print(msg, file=sys.stderr, flush=True)


# Per-instance, in memory: Cloud Run may run several containers, so this
# bounds abuse rather than preventing it. That is the right trade here --
# a shared counter would mean a datastore round trip on every question to
# defend a site a few hundred people use.
_recent = {}


def over_rate_limit(ip):
    now = time.monotonic()
    seen = _recent.setdefault(ip, deque())
    while seen and now - seen[0] > 60:
        seen.popleft()
    if not seen:
        # Drop callers who have gone quiet, so the map cannot grow forever.
        # Judged by their last visit: a queue only empties when its own
        # caller comes back, so waiting for empty ones dropped nobody.
        for other in [k for k, v in _recent.items()
                      if k != ip and (not v or now - v[-1] > 60)]:
            del _recent[other]
    if len(seen) >= RATE_PER_MIN:
        return True
    seen.append(now)
    return False


def client_ip():
    forwarded = request.headers.get("X-Forwarded-For", "")
    return forwarded.split(",")[0].strip() or request.remote_addr or "unknown"


def embedding_model():
    """
    The model that embedded the chunks, read from Firestore rather than
    hardcoded. Index and query MUST use the same model: a mismatch returns
    plausible-looking nonsense with no error, so this is read from the
    source of truth and cached for the life of the process.
    """
    if not hasattr(embedding_model, "_cached"):
        snap = db.document("_meta/embedding").get(timeout=FIRESTORE_TIMEOUT)
        if not snap.exists:
            raise RuntimeError(
                "No _meta/embedding document in Firestore. Run "
                "embed_to_firestore.py load before starting the service."
            )
        embedding_model._cached = snap.to_dict()["model"]
        log(f"Embedding model (from _meta): {embedding_model._cached}")
    return embedding_model._cached


def embed(text):
    r = openai.embeddings.create(model=embedding_model(), input=text)
    return r.data[0].embedding


# A local agreement binds one plant. Sterling Heights language is simply
# wrong for a member at Toledo, and wrong with the confidence of a citation,
# so a local agreement is only ever retrievable for its own plant. The
# national agreement and the letters book apply everywhere.
LOCAL_AGREEMENTS = {
    "sterling-heights": "Local 1700 Agreement",
}
PLANT_SPECIFIC = set(LOCAL_AGREEMENTS.values())

# What is actually in the index, read from the index itself rather than
# listed here by hand, so it cannot drift from the truth. Exhibit B sat
# unloaded for weeks and health care questions simply came back thin, with
# nothing anywhere saying why. A member is owed the difference between "the
# contract does not give you that" and "this site has not been given that
# book yet" -- those are opposite answers, and the second is our fault.
# One pass over the index gives both the list of books and a map from
# section number to the chunk that holds it. Six hours because it only
# changes when the books are reloaded, and a full scan is 2,000-odd
# document reads that a member should not be paying for on every question.
_index_cache = {"at": 0.0, "sources": [], "sections": {}}
INDEX_TTL = int(os.environ.get("INDEX_TTL", "21600"))

# A failed index read costs the member the cross-referenced half of
# their answer and says nothing, so it is worth another go before
# giving up on it.
INDEX_TRIES = int(os.environ.get("INDEX_TRIES", "3"))
INDEX_RETRY_WAIT = float(os.environ.get("INDEX_RETRY_WAIT", "0.4"))

# Passed explicitly to .stream() to dodge a library bug, not for the
# retrying. google-cloud-firestore decides whether a faulted stream can
# be restarted by reading transport.run_query._retry -- the raw gRPC
# stub, which has no such attribute, so a mid-stream UNAVAILABLE or
# DeadlineExceeded surfaces as "'_UnaryStreamMultiCallable' object has
# no attribute '_retry'" instead of restarting. Still open upstream
# (googleapis/google-cloud-python#19129, #18768) and still present in
# 2.34.x, which is what we are on, so there is no version to pin to.
# That branch is only taken when the caller leaves retry at DEFAULT.
# Hand it a real Retry and the attribute is never read. The predicate
# is built from TRANSIENT further down this file rather than
# api_core's if_transient_error, which does not count DeadlineExceeded
# -- and a deadline mid-stream is one of the errors that triggers
# this. See INDEX_RETRY, defined with TRANSIENT.

# "(95) Holidays Designated" -> "95". The books number their sections this
# way in the citation, which is also how they refer to each other.
SECTION_KEY = re.compile(r"\((\d{1,3})\)")

# Exhibit B, the Pension Agreement and the Savings Plan do not. They are
# built as "Article II. GROUP LIFE AND DISABILITY INSURANCE > Section 9.
# Schedule of Benefits", and they point at each other the same way: "the
# Schedule of Benefits set forth in Article II., Section 9". Keyed on the
# number alone those collide -- Article I and Article II both have a
# Section 3 -- so an article/section key carries both.
ARTICLE_IN_CRUMB = re.compile(r"^Article\s+([IVXLCDM]+|\d{1,2})\b", re.I)
SECTION_IN_CRUMB = re.compile(r"^Section\s+(\d{1,3})\b", re.I)


def read_index():
    now = time.monotonic()
    if _index_cache["sources"] and now - _index_cache["at"] < INDEX_TTL:
        return _index_cache
    # Retried, because failing here is invisible. An empty index makes
    # follow_references return its input untouched, so the member gets
    # an answer that cites correctly and is missing the half that was
    # cross-referenced -- no error, no 503, nothing in the answer that
    # says so. On 16 December the first call of a run died with
    # "'_UnaryStreamMultiCallable' object has no attribute '_retry'", a
    # version mismatch in the Firestore stack rather than a network
    # blip, and a later call in the same process succeeded. Two runs
    # that night silently lost every followed section that way, and the
    # variance was being blamed on the model.
    for attempt in range(INDEX_TRIES):
        try:
            return _build_index(now)
        except Exception as e:
            log(f"Could not read the index (attempt {attempt + 1} of "
                f"{INDEX_TRIES}): {type(e).__name__}: {e}")
            if attempt + 1 < INDEX_TRIES:
                time.sleep(INDEX_RETRY_WAIT * (attempt + 1))

    log("The index could not be read. Cross-references will not be "
        "followed for this answer, which may leave out a section the "
        "excerpts point at.")
    return _index_cache


def _build_index(now):
    """One attempt at the index. Raises; the caller retries and logs."""
    sources, sections = set(), {}
    for doc in db.collection(COLLECTION).select(
            ["source", "citation"]).limit(8000).stream(retry=INDEX_RETRY):
        d = doc.to_dict()
        src = d.get("source")
        if not src:
            continue
        sources.add(src)
        # The deepest crumb is the section this chunk opens; a chunk
        # that merely continues a section keeps the same key, so a
        # key holds every chunk of its section, the opening first.
        # Chunk ids are "<prefix>-00042", so streaming returns them
        # in document order and the list is in reading order.
        crumbs = [c.strip() for c in (d.get("citation") or "").split(">")]
        if len(crumbs) < 2:
            continue
        found = SECTION_KEY.match(crumbs[-1])
        if found:
            sections.setdefault((src, found.group(1)), []).append(doc.id)

        # Article/section books, keyed on both. A three-part key cannot
        # collide with the two-part ones above, so one dict serves both
        # styles and the fetch path does not have to know which it got.
        key = article_section_of(d)
        if key:
            sections.setdefault(key, []).append(doc.id)
    _index_cache.update(at=now, sources=sorted(sources), sections=sections)
    parts = sum(len(v) for v in sections.values())
    log(f"Index: {len(sources)} books, {len(sections)} numbered "
        f"sections, {parts} chunks under them")
    return _index_cache


def indexed_sources():
    return read_index()["sources"]


def article_section_of(chunk):
    """(source, article, section) for a chunk of an article/section book.

    None for the National Agreement and the LMA book, which number their
    sections "(95)" and have no articles -- so nothing here changes how
    those two behave.
    """
    src = chunk.get("source")
    if not src:
        return None
    art = sec = None
    for crumb in (chunk.get("citation") or "").split(">"):
        crumb = crumb.strip()
        hit = ARTICLE_IN_CRUMB.match(crumb)
        if hit:
            art, sec = hit.group(1).upper(), None
            continue
        hit = SECTION_IN_CRUMB.match(crumb)
        if hit:
            sec = hit.group(1)
    return (src, art, sec) if art and sec else None


# ---------------------------------------------------------------- food trucks
#
# The one thing in here that is NOT from the books. The Local posts a food
# truck schedule; this is that posting, retyped. It is deliberately kept out
# of the Firestore index and off the retrieval road, because a contract tool
# that quietly mixes stored text into cited answers is the failure this
# project already had once. An answer built from this carries no citation,
# says where it came from, and says when it was posted.
#
# A schedule nobody updates is worse than no schedule: it states last month's
# trucks with the same confidence as today's. So the file carries the week it
# covers, and past that week the answer says so instead of reading it out.

FOOD_TRUCKS_FILE = os.environ.get("FOOD_TRUCKS_FILE", "food_trucks.json")
_trucks_cache = {"mtime": None, "data": None}

# Narrow on purpose. A member asking about the contract must never be handed
# a lunch menu, so this only fires on wording that cannot mean anything else.
FOOD_TRUCK_RE = re.compile(
    r"\b("
    r"food\s*trucks?|lunch\s*trucks?|taco\s*trucks?|roach\s*coach"
    r"|what(?:'s| is)\s+(?:for\s+)?lunch"
    r"|who(?:'s| is)\s+(?:out\s+there|here)\s+today"
    r")\b", re.IGNORECASE)

DAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday",
             "Saturday", "Sunday"]


def load_food_trucks():
    """The schedule as it stands on disk, re-read when the file changes."""
    try:
        mtime = os.path.getmtime(FOOD_TRUCKS_FILE)
    except OSError:
        return None
    if _trucks_cache["mtime"] == mtime:
        return _trucks_cache["data"]
    try:
        with open(FOOD_TRUCKS_FILE) as fh:
            data = json.load(fh)
    except (OSError, ValueError) as e:
        log(f"food_trucks.json unreadable: {e}")
        return None
    _trucks_cache.update(mtime=mtime, data=data)
    return data


def food_truck_answer(plant=None, now=None):
    """Answer the food truck question for this member's plant.

    Returns plain text. No citation: this is not from the books, and
    dressing it up as though it were is the whole thing to avoid.

    Keyed by plant, because the trucks at Sterling Heights tell a member
    at Warren Truck nothing and telling them confidently is worse than
    saying nothing.
    """
    now = now or datetime.now(PLANT_TZ)
    plants = (load_food_trucks() or {}).get("plants") or {}
    data = plants.get((plant or "").strip().lower())

    if not data:
        if plant:
            return ("I don't have a food truck schedule for your plant. "
                    "Your Local is the place to check.")
        return ("I don't know which plant you are at, so I can't tell you "
                "whose food truck schedule to look at. Pick your plant and "
                "ask again.")

    where = data.get("source") or "the Local"
    url = data.get("url")

    # The link is the answer, and the only part of it that cannot go stale.
    # Typed-in days are a convenience on top; without them this still works.
    if not data.get("days"):
        if url:
            return (f"{where} posts the food truck schedule on their site, "
                    f"and it changes month to month, so the current one is "
                    f"always there:\n\n"
                    f"[{where} food truck schedules]({url})\n\n"
                    "This is plant information from " + where +
                    ", not part of the contract.")
        return ("I don't have a food truck schedule posted right now. "
                f"{where} posts it, so that is the place to check.")

    posted = data.get("posted_for")
    week = None
    if posted:
        try:
            week = datetime.strptime(posted, "%Y-%m-%d").date()
        except ValueError:
            week = None

    lines = []
    if week and (now.date() - week).days >= 7:
        lines.append(
            f"What I have here is the week of {week.strftime('%B %-d')}, "
            f"which is out of date." +
            (f" The current one is on the Local's site: "
             f"[{where} food truck schedules]({url})"
             if url else f" Check with {where}.") +
            " For what it is worth, here is the old one:")
    elif week:
        lines.append(f"Food trucks for the week of {week.strftime('%B %-d')}, "
                     f"posted by {where}:")
    else:
        lines.append(f"Food truck schedule, posted by {where}:")

    by_day = {d.get("day"): d for d in data["days"] if d.get("day")}
    today_name = now.strftime("%A")
    for day in DAY_ORDER:
        entry = by_day.get(day)
        if not entry:
            continue
        trucks = entry.get("trucks") or []
        if not trucks:
            continue
        mark = " (today)" if day == today_name else ""
        lines.append("")
        lines.append(f"{day}{mark}")
        for t in trucks:
            bits = [t.get("name") or "a truck"]
            if t.get("where"):
                bits.append(t["where"])
            if t.get("hours"):
                bits.append(t["hours"])
            lines.append("  - " + ", ".join(bits))

    if len(lines) == 1:
        return (f"{where} posted a schedule but no trucks are listed on it.")

    lines.append("")
    if url:
        lines.append(f"The Local's own posting, always the current one: "
                     f"[{where} food truck schedules]({url})")
        lines.append("")
    lines.append("This is plant information from " + where +
                 ", not part of the contract.")
    return "\n".join(lines)


# ------------------------------------------------------------------ podcast
#
# Summaries of the Local's plant update videos. Like the food trucks, not
# from the books and never served as though it were -- but with a sharper
# edge, because this puts words near the mouths of named people a member
# works alongside. The captions these are drafted from are machine-made and
# misname people, so an entry is served only once a human has read it
# against the recording and set reviewed: true. draft_episode.py writes
# drafts; nothing publishes itself.

PODCAST_FILE = os.environ.get("PODCAST_FILE", "podcast.json")
EPISODES = os.environ.get("EPISODE_COLLECTION", "episodes")

# Episodes live in Firestore, not in the image.
#
# They were a file until 19 December, which made every summary -- every
# draft, every correction, every approval -- a commit and a deploy.
# Tolerable for a person doing it monthly, and wrong for anything on a
# schedule: a job would have to rebuild and ship the service in order
# to publish a paragraph. It also meant a deploy could take an approved
# episode off members' phones, which one did, at 17:52 that evening.
#
# Cached for a minute rather than read per request. The shelf and every
# podcast question come through here, and an episode appearing sixty
# seconds after approval is a problem nobody has.
EPISODE_TTL = int(os.environ.get("EPISODE_TTL", "60"))
_podcast_cache = {"at": 0.0, "data": None}


def podcast_from_file():
    """The file, still read when Firestore has nothing or cannot answer.

    Not dead weight. It is what the shelf falls back to if Firestore is
    unreachable, and the member-facing cost of that difference is the
    whole episode list going blank versus going slightly stale.
    """
    try:
        with open(PODCAST_FILE) as fh:
            return json.load(fh)
    except (OSError, ValueError) as e:
        log(f"podcast.json unreadable: {e}")
        return None


def load_podcast():
    now = time.time()
    if _podcast_cache["data"] is not None and \
            now - _podcast_cache["at"] < EPISODE_TTL:
        return _podcast_cache["data"]

    data = None
    try:
        docs = list(db.collection(EPISODES).stream(retry=INDEX_RETRY))
        episodes = []
        for doc in docs:
            e = doc.to_dict() or {}
            e.setdefault("id", doc.id)
            episodes.append(e)
        if episodes:
            episodes.sort(key=lambda e: e.get("published") or "",
                          reverse=True)
            data = {"episodes": episodes}
    except Exception as e:
        # Falling through to the file rather than failing: a member
        # asking about the podcast should get last week's answer, not
        # an error, when Firestore has a bad minute.
        log(f"Could not read episodes from Firestore: "
            f"{type(e).__name__}: {e}")

    if data is None:
        data = podcast_from_file()

    _podcast_cache.update(at=now, data=data)
    return data


# Narrow on purpose, same as the food truck matcher. A member asking what
# the contract says about plant closings must not be handed a podcast
# summary because the word "plant" appeared.
PODCAST_RE = re.compile(
    r"\b("
    r"podcast"
    r"|plant\s+updates?\b"
    r"|(?:latest|last|recent|newest)\s+(?:episode|video)"
    r"|episode\s+summary"
    r")\b", re.IGNORECASE)

# Asking for the shelf rather than a book: which episodes exist.
PODCAST_LIST_RE = re.compile(
    r"\b("
    r"(?:other|past|previous|older|earlier|all|every|which|what)\s+"
    r"(?:the\s+)?(?:podcast\s+)?episodes?"
    r"|episode\s+list|list\s+(?:of\s+)?episodes?"
    r")\b"
    # Only as the whole message. Loose, it took "what else is there for
    # vacation?" away from the contract and answered with the episode list.
    r"|^\s*what\s+(?:else|other)\s+is\s+there\s*\??\s*$", re.IGNORECASE)

# Asking for the whole of one episode rather than the opening points.
#
# Deliberately loose. The first version wanted "all of the points" and
# missed "give me all of the latest podcast", which is how a person
# actually says it. The two failures are not symmetrical: matching too
# eagerly shows a member more of an episode than they asked for, and
# matching too little strands them with five bullets and no way
# through. The list check runs before this one, so "all episodes" is
# still the shelf rather than one long episode.
PODCAST_ALL_RE = re.compile(
    r"\b(all|everything|every|rest|whole|full|complete|entire"
    r"|more\s+(?:points?|detail))\b", re.IGNORECASE)

MONTHS = ("january february march april may june july august september "
          "october november december").split()

# How many points a summary leads with. Fifteen bullets is a wall on a
# phone, and the member who wants all fifteen can say so -- which is the
# same bargain the rest of the app makes.
SHORT_BULLETS = int(os.environ.get("PODCAST_SHORT_BULLETS", "5"))

# Words too common to tell two episodes apart. Every episode is about
# the plant, the union, the local and the members, so matching on those
# would hand back whichever happened to say "plant" most.
PODCAST_STOP = frozenset("""
a an and are as at be been but by can did do does for from get got had
has have he her him his how i if in is it its me my no not of on or our
out say said she so than that the their them then there these they this
to up was we were what when where which who will with would you your
about does episode podcast plant local union member members meeting
said says speaker told talk talked
""".split())


def seconds(stamp):
    """"32:36" -> 1956, so a timestamp can be tapped.

    A stamp we cannot read is dropped rather than guessed at: a link to
    the wrong minute of a 50-minute video wastes more of a member's time
    than no link at all.
    """
    parts = (stamp or "").strip().split(":")
    if not 2 <= len(parts) <= 3:
        return None
    try:
        nums = [int(x) for x in parts]
    except ValueError:
        return None
    if any(n < 0 for n in nums) or any(n > 59 for n in nums[1:]):
        return None
    out = 0
    for n in nums:
        out = out * 60 + n
    return out


def at_link(url, stamp):
    """A timestamp a member can tap to land on the moment itself."""
    secs = seconds(stamp)
    if not url or secs is None:
        return stamp or ""
    joiner = "&" if "?" in url else "?"
    return f"[{stamp}]({url}{joiner}t={secs}s)"


def podcast_words(text):
    """Content words of a question or a summary, for matching."""
    return {w for w in re.findall(r"[a-z0-9']{3,}", (text or "").lower())
            if w not in PODCAST_STOP}


def episode_matches(question, episodes):
    """Episodes ranked by how much of the question they actually answer.

    Scored against the bullet text, not the topics list. The drafter
    writes topics and they read like a model's notes to itself --
    "2028 and accountability", "medical/attendance, transfers, and job
    cuts" -- so a member's word lands in them only by luck. The bullets
    are what the member will read, which makes them the honest thing to
    search, and the title and topics are worth a point on top.

    Returns [(score, episode)] best first, nothing scoring zero.
    """
    asked = podcast_words(question)
    if not asked:
        return []
    ranked = []
    for e in episodes:
        body = " ".join(
            [(b.get("point") or "") for b in e.get("bullets") or []]
            + [e.get("title") or ""] + list(e.get("topics") or []))
        hits = asked & podcast_words(body)
        if not hits:
            continue
        # A word in the title or topics says what the episode is ABOUT;
        # the same word buried in one bullet says only that it came up.
        heading = podcast_words(
            (e.get("title") or "") + " " + " ".join(e.get("topics") or []))
        score = len(hits) + len(hits & heading)
        ranked.append((score, e))
    ranked.sort(key=lambda se: (-se[0], se[1].get("published") or ""))
    return ranked


def episode_for_month(question, episodes):
    """"the October one", "December 17" -> that episode."""
    low = (question or "").lower()
    for e in episodes:
        when = e.get("published") or ""
        parts = when.split("-")
        if len(parts) != 3:
            continue
        year, month, day = parts
        name = MONTHS[int(month) - 1] if month.isdigit() and \
            1 <= int(month) <= 12 else ""
        if not name or name not in low:
            continue
        # A month alone is enough when only one episode falls in it;
        # when two do, the day has to decide, and without one we would
        # be guessing which of them the member meant.
        same = [x for x in episodes
                if (x.get("published") or "")[:7] == when[:7]]
        if len(same) == 1:
            return e
        if re.search(rf"\b{int(day)}(?:st|nd|rd|th)?\b", low):
            return e
    return None


def episode_block(e, full=False):
    """One episode as a member reads it. Short by default."""
    out = []
    when = e.get("published")
    title = e.get("title") or "Plant update"
    out.append(f"**{title}**" + (f" \u2014 {when}" if when else ""))

    url = e.get("url")
    bullets = [b for b in (e.get("bullets") or [])
               if (b.get("point") or "").strip()]

    # A human can mark the points that matter; until someone has, the
    # opening ones stand in and the wording says so rather than
    # implying a judgement nobody made.
    keyed = [b for b in bullets if b.get("key") is True]
    if full or len(bullets) <= SHORT_BULLETS:
        shown, rest, picked = bullets, 0, False
    elif keyed:
        shown = keyed[:SHORT_BULLETS]
        rest, picked = len(bullets) - len(shown), True
    else:
        shown = bullets[:SHORT_BULLETS]
        rest, picked = len(bullets) - len(shown), False

    lines = []
    for b in shown:
        point = (b.get("point") or "").strip()
        stamp = at_link(url, (b.get("at") or "").strip())
        lines.append(f"- {stamp} \u2014 {point}" if stamp else f"- {point}")
    if lines:
        out.append("\n".join(lines))

    if rest:
        which = "The points" if picked else f"The first {len(shown)}"
        out.append(f"{which} of {len(bullets)}. Ask for the rest and "
                   f"I'll give you the whole episode.")
    if url:
        out.append(f"[Watch the episode]({url})")
    return out


def episode_list_answer(episodes):
    """The shelf: what there is to ask for."""
    out = ["**Local 1700 podcast \u2014 summaries on file**"]
    lines = []
    for e in episodes:
        when = e.get("published") or ""
        title = e.get("title") or "Plant update"
        url = e.get("url")
        name = f"[{title}]({url})" if url else title
        count = len([b for b in (e.get("bullets") or [])
                     if (b.get("point") or "").strip()])
        lines.append(f"- {when} \u2014 {name} ({count} points)")
    out.append("\n".join(lines))
    out.append("Ask about any of them by name, by month, or by what you "
               "want to know \u2014 \"what did the podcast say about "
               "benefits?\" works.")
    return out


def podcast_answer(limit=1, question=""):
    """What the Local said, picked to match what was asked.

    Unreviewed drafts are not an answer, so when nothing has been checked
    this says so and points at the channel rather than inventing a
    summary or staying silent.

    Until 19 December this served the newest episode and nothing else,
    whatever the question. That was fine while October was the only one
    on file and wrong the moment there were three: a member asking what
    was said about benefits got the conditions episode because it was a
    day newer, and the episode they wanted was unreachable from the only
    surface they had.
    """
    eps = reviewed_episodes()
    if not eps:
        return ("I don't have a summary of the Local's podcast yet. The "
                "episodes are on the Local 1700 YouTube channel \u2014 a "
                "summary shows up here once someone at the Local has "
                "checked it against the recording.")

    tail = ("That's a summary of what was said at the Local, not "
            "contract language, so it carries no citation.")

    if question and PODCAST_LIST_RE.search(question):
        return "\n\n".join(episode_list_answer(eps) + [tail])

    full = bool(question and PODCAST_ALL_RE.search(question))

    chosen = None
    if question:
        chosen = episode_for_month(question, eps)
        if not chosen:
            ranked = episode_matches(question, eps)
            # Two points is the floor: one shared word is a coincidence
            # in summaries that all discuss the same plant. Below it the
            # newest episode is the better answer, and it is what a
            # member who asked nothing specific expects anyway.
            if ranked and ranked[0][0] >= 2:
                chosen = ranked[0][1]

    blocks = []
    if chosen:
        blocks += episode_block(chosen, full=full)
        others = [e for e in eps if e is not chosen]
        if others:
            blocks.append(f"{len(others)} other episode"
                          f"{'s' if len(others) > 1 else ''} on file \u2014 "
                          f"ask for the list.")
    else:
        for e in eps[:max(1, limit)]:
            blocks += episode_block(e, full=full)
        if len(eps) > 1:
            blocks.append(f"{len(eps) - 1} earlier episode"
                          f"{'s' if len(eps) > 2 else ''} on file \u2014 "
                          f"ask for the list.")

    blocks.append(tail)
    return "\n\n".join(blocks)


def reviewed_episodes(limit=None):
    """Only what a person has checked. A draft is not an answer."""
    eps = (load_podcast() or {}).get("episodes") or []
    out = [e for e in eps if e.get("reviewed") is True]
    out.sort(key=lambda e: e.get("published") or "", reverse=True)
    return out[:limit] if limit else out


def available_books(plant=None):
    """The books this member can actually be answered from."""
    mine = LOCAL_AGREEMENTS.get((plant or "").strip().lower())
    return [s for s in indexed_sources()
            if s not in PLANT_SPECIFIC or s == mine]


# Firestore's vector search is a gRPC stream, and a stream can be dropped
# mid-flight for reasons that have nothing to do with the query -- "Stream
# removed (ping timeout)" is the usual one. Retrying costs a member a second;
# not retrying costs them their answer.
TRANSIENT = (gexc.ServiceUnavailable, gexc.DeadlineExceeded,
             gexc.InternalServerError, gexc.Aborted)

# What /chat treats as "the contract could not be read". RetryError is
# separate because it is what the client raises once its own deadline is
# spent -- the 13 December credentials failure surfaced as RetryError
# wrapping a 503, and nothing in TRANSIENT would have caught it. It is
# kept out of TRANSIENT itself so that nearest() does not retry a call
# that has already exhausted its retries.
UNREACHABLE = TRANSIENT + (gexc.RetryError,)

# Handed to the index stream so google-cloud-firestore never reads the
# missing transport.run_query._retry. Same errors nearest() retries.
INDEX_RETRY = gretry.Retry(predicate=gretry.if_exception_type(*TRANSIENT))


def nearest(vector, limit, attempts=3):
    for attempt in range(1, attempts + 1):
        try:
            return db.collection(COLLECTION).find_nearest(
                vector_field="embedding",
                query_vector=Vector(vector),
                distance_measure=DistanceMeasure.COSINE,
                limit=limit,
            ).get()
        except TRANSIENT as e:
            if attempt == attempts:
                raise
            wait = 0.4 * (2 ** (attempt - 1))
            log(f"Vector search {type(e).__name__}, retry {attempt} in {wait}s")
            time.sleep(wait)


# "...holidays designated in Section (95)", "Sections (86) and (87) above".
# The parentheses matter: "Section 302(c) of the Labor-Management Relations
# Act" and "section 151 of the Internal Revenue Code" are federal law, not
# anything in these books, and chasing them would be chasing nothing.
INTERNAL_REF = re.compile(r"\b[Ss]ections?\s*((?:\(\d{1,3}\)[\s,]*(?:and|through|to)?\s*)+)")

# The other three books' way of pointing: "set forth in Article II.,
# Section 9", or "Section 3 of Article V". Both orders, with or without
# the comma and the full stop.
ARTICLE_SECTION_REF = re.compile(
    r"\bArticle\s+([IVXLCDM]+|\d{1,2})\.?\s*,?\s*Section\s+(\d{1,3})\b"
    r"|\bSection\s+(\d{1,3})\s*,?\s*of\s+(?:this\s+)?Article\s+([IVXLCDM]+|\d{1,2})\b",
    re.I)

# A bare "Section 9" inside one of those books means this article's
# Section 9. Only ever resolved against the article the chunk is already
# in, which is what keeps it from firing across a whole book -- and it
# cannot collide with INTERNAL_REF, which needs the parentheses.
BARE_SECTION_REF = re.compile(r"\bSection\s+(\d{1,3})\b")

# Whose sections a book means when it says "Section (86)". A letter of
# understanding numbers itself "(73)", but the sections it talks about
# are the National Agreement's: every "Section (N)" in the letters a live
# run retrieved on 21 December was one, and the letters call each other
# "Letter (216)". Resolved against its own book, letter (73) quoting
# Section (86) Time and One-Half fetched letter (86), PAA Requests.
SECTIONS_BELONG_TO = {"LMA Book": "National Agreement"}

MAX_FOLLOWED = int(os.environ.get("MAX_FOLLOWED_REFS", "3"))

# How many sections a followed chunk may itself point at. Smaller than
# MAX_FOLLOWED on purpose: the first hop is what the question reached,
# the second is what that reached, and the fan-out multiplies. Set it
# to 0 to turn the second hop off.
MAX_SECOND_HOP = int(os.environ.get("MAX_SECOND_HOP", "2"))

# A section is often more than one chunk, and the chunk that opens it is
# often the one that says least. (79) Vacation Time Off is three: the
# first is about summer vacation replacements and scheduling, and the
# rule a member actually needs -- vacation leave "rounded out to periods
# of full weeks", which is what turns the 100 hours in the (104) table
# into time off -- is in the second. Following used to fetch the opening
# and stop, so that rule was unreachable however many sections pointed
# at it, and the bot answered with the pay figure alone.
#
# So the continuations are fetched too, until this many characters of
# followed text have been taken. A budget rather than a count: three
# short continuations are worth more than one long one, and the excerpts
# that answered the question still have to fit.
FOLLOW_CHARS = int(os.environ.get("FOLLOW_CHARS", "6000"))

# The agreement's own cross-reference table, from pages 184-187 of the
# national agreement. It records connections the text does not state:
# nothing in Section 61 mentions Section 47, but the UAW published that
# the two are read together. See connected_language.py.
#
# Capped lower than text references on purpose. A reference written into
# a clause is part of what that clause says; this table is related
# reading, and Section 61 alone lists nine. The excerpts that answered
# the question have to stay in the context window.
CONNECTED_FILE = os.environ.get("CONNECTED_FILE", "connected_language.json")
MAX_CONNECTED = int(os.environ.get("MAX_CONNECTED_REFS", "2"))

# How many search-hit sections get the rest of their chunks pulled in,
# best-ranked first. Eight is above any plausible number of search hits,
# so in practice every section the question landed in gets a turn: the
# real bound is NEIGHBORS, and PARTIAL_CHARS below is what bounds the
# context. A smaller cap kept losing the section with the answer in it,
# because rank does not know which section that is. On 16 December two
# slots lost (104) behind two LMA sections; four slots lost it again
# when the same question typed with a capital W retrieved (337) as well
# and pushed (104) to fifth. Raising it is nearly free -- a search hit
# usually IS its section's opening chunk, so the first fetch finds it
# already in hand. Four to eight was one chunk and forty characters.
MAX_PARTIAL = int(os.environ.get("MAX_PARTIAL_SECTIONS", "8"))

# And their own budget, spent before the cross-references get theirs.
# Three thousand is two or three more chunks of a long section -- enough
# to reach a table a few chunks past the paragraph that matched, which
# is where (104) Payment Schedules keeps the one that matters.
PARTIAL_CHARS = int(os.environ.get("PARTIAL_CHARS", "3000"))

# What one floor section may contribute. Deliberately much larger than
# the budgets above, because it is not the same kind of number: those
# ration optional work, this one caps a guarantee. (95) Holidays
# Designated is about 4,500 characters across three chunks and the
# member asked for all of it; (104) Payment Schedules is six chunks.
# The cap is here so that a pathologically long section cannot swallow
# the context window, and for no other reason.
FLOOR_CHARS = int(os.environ.get("FLOOR_CHARS", "9000"))

_connected_cache = {"mtime": None, "data": None}

# Which book each side of the table lives in.
CONNECTED_SOURCE = {
    "section": "National Agreement",
    "letter": "LMA Book",
}


def load_connected():
    """{(source, num): [(source, num), ...]}, or {} if there is no table."""
    try:
        mtime = os.path.getmtime(CONNECTED_FILE)
    except OSError:
        return {}
    if _connected_cache["mtime"] == mtime:
        return _connected_cache["data"]

    out = {}
    try:
        with open(CONNECTED_FILE) as fh:
            entries = json.load(fh).get("entries") or []
    except (OSError, ValueError) as e:
        log(f"connected_language.json unreadable: {e}")
        return {}

    for e in entries:
        src = CONNECTED_SOURCE.get(e.get("kind"))
        if not src:
            continue                      # MOUs are not numbered in the index
        refs = [(CONNECTED_SOURCE[r["kind"]], r["num"])
                for r in e.get("refs") or []
                if r.get("kind") in CONNECTED_SOURCE and r.get("num")]
        if refs:
            out.setdefault((src, e["num"]), []).extend(refs)

    _connected_cache.update(mtime=mtime, data=out)
    log(f"Connected language: {len(out)} entries")
    return out


def load_chunk(doc_id):
    """One chunk by id, without its embedding, or None if it is not there."""
    doc = db.collection(COLLECTION).document(doc_id).get()
    if not doc.exists:
        return None
    chunk = doc.to_dict()
    chunk.pop("embedding", None)
    chunk.setdefault("id", doc.id)
    return chunk


def follow_references(chunks):
    """Pull in the sections the retrieved text points at.

    A contract is built out of cross-references: (87) Double Time says
    holidays are the ones designated in (95), and (95) is a different
    section that the search for "double time" has no reason to return. The
    member then gets half an answer -- correctly cited, and still half.

    Only sections of the book the text means (its own, except that the
    letters point at the National Agreement: SECTIONS_BELONG_TO), only
    ones not already in hand, and capped, so a densely cross-referenced
    clause cannot crowd out the excerpts that actually answered the
    question.
    """
    index = read_index()["sections"]
    if not index:
        return chunks

    # Ordered, because which section gets finished depends on it. `rank`
    # keeps where each section first appeared in the search results.
    rank = {}
    for position, c in enumerate(chunks):
        found = SECTION_KEY.match(
            ((c.get("citation") or "").split(">")[-1]).strip())
        if found:
            rank.setdefault((c.get("source"), found.group(1)), position)
        art_sec = article_section_of(c)
        if art_sec:
            rank.setdefault(art_sec, position)
    have = set(rank)
    wanted, seen_ids = [], {c.get("id") for c in chunks}

    def want(key):
        if key in have or key in wanted:
            return
        if key in index and index[key][0] not in seen_ids:
            wanted.append(key)

    def collect(source_chunks):
        """Queue every section the given chunks point at."""
        for c in source_chunks:
            src = c.get("source")
            text = c.get("text") or ""
            for group in INTERNAL_REF.findall(text):
                for num in SECTION_KEY.findall(group):
                    want((SECTIONS_BELONG_TO.get(src, src), num))

            # The article/section books. A named article wins; a bare
            # "Section 9" is read as this chunk's own article, and only
            # when the chunk sits in one.
            here = article_section_of(c)
            for a1, s1, s2, a2 in ARTICLE_SECTION_REF.findall(text):
                want((src, (a1 or a2).upper(), s1 or s2))
            if here:
                for num in BARE_SECTION_REF.findall(text):
                    want((src, here[1], num))

    collect(chunks)

    # Published connections, after the ones the text states. A section can
    # appear in both lists; it is only fetched once either way.
    linked = []
    connected = load_connected()
    if connected:
        # Only the two-part keys: the published table is the National
        # Agreement's, and an article/section key is a different shape.
        for here in sorted(k for k in have if len(k) == 2):
            for key in connected.get(here, []):
                if key in have or key in wanted or key in linked:
                    continue
                if key in index and index[key][0] not in seen_ids:
                    linked.append(key)

    # A section the search landed in contributes only the one chunk that
    # matched, and `want` refuses it afterwards because `have` records
    # sections rather than chunks. (104) Payment Schedules is six chunks.
    # On 16 December "what days off do i have available?" matched its
    # paid-absence payout prose; the hours-by-seniority percentages two
    # chunks away were never eligible, so the answer cited (104) and gave
    # not one figure out of it, and three prompt rules written that night
    # told the model to print a table it had never been shown.
    #
    # These go first. A section the member's question actually landed in
    # has a better claim on the budget than one named in passing: that
    # same run spent two of its three followed slots on (277), which was
    # only mentioned by name.
    # Best-ranked section first, not alphabetical. Sorting by source put
    # "LMA Book" ahead of "National Agreement" for no reason connected to
    # the question, and on 16 December that cost a member the answer: a
    # live query retrieved (246) Alternative Work Schedules, (337)
    # Battery Manufacturing and (104) Payment Schedules, the two LMA
    # sections took both slots on the strength of their book's name, and
    # the hours-by-seniority table in (104) -- the thing actually asked
    # for -- was never fetched. Reproduced against the fake: add (337)
    # to the same retrieval and the table disappears.
    partial = [key for key in sorted(have, key=lambda k: rank[k])
               if key in index and len(index[key]) > 1
               and any(cid not in seen_ids for cid in index[key])]

    finishing = [(k, "same-section") for k in partial[:MAX_PARTIAL]]
    following = ([(k, "text") for k in wanted[:MAX_FOLLOWED]]
                 + [(k, "table") for k in linked[:MAX_CONNECTED]])

    def fetch(doc_id):
        if doc_id in seen_ids:
            return None
        try:
            extra = load_chunk(doc_id)
        except Exception as e:
            log(f"Could not follow {doc_id}: {e}")
            return None
        if extra is None:
            return None
        seen_ids.add(doc_id)
        chunks.append(extra)
        return len(extra.get("text") or "")

    def name(key):
        return (f"({key[1]})" if len(key) == 2
                else f"Article {key[1]}, Section {key[2]}")

    def expand(group, budget):
        """Opening chunk of each section, then continuations round-robin.

        A round at a time so the budget is shared between the sections
        instead of going entirely to whichever one happens to be longest.

        The openings are NOT charged to the budget, and that is the
        whole point of this function working at all. They used to be,
        and the arithmetic killed the feature silently: on 17 December
        the finishing group held (337) of the LMA Book, (104), (79) and
        (11), their four opening chunks came to about 4,000 characters,
        PARTIAL_CHARS is 3,000, and so `while spent < budget` was false
        before the first round. Every section contributed its opening
        chunk and nothing else, which is exactly the failure
        section-finishing was written on 16 December to fix. It had
        never once finished a section in production with more than two
        in the group, and nothing said so -- the log prints a line per
        opening, so a run that finished nothing looks busy.

        The openings are mandatory anyway: fetching chunk 1 of a
        section the member's question landed in is not optional work
        that a budget should be able to refuse. The budget exists to
        stop one long section eating the context, and that is what the
        continuations below are.
        """
        spent = 0
        opened = 0
        for key, why in group:
            took = fetch(index[key][0])
            if took is None:
                continue
            opened += took
            parts = len(index[key])
            log(f"Followed {why} reference to {name(key)} in {key[0]}"
                + (f" (chunk 1 of {parts})" if parts > 1 else ""))

        # Runs to the end of the longest section, not until a round adds
        # nothing. A round adds nothing when the chunk at that depth is
        # already in hand, which is common -- it is a search hit -- and
        # stopping there left the chunks after it unfetched with budget
        # to spare.
        deepest = max((len(index[k]) for k, _why in group), default=0)
        depth = 1
        while spent < budget and depth < deepest:
            for key, why in group:
                if depth < len(index[key]) and spent < budget:
                    took = fetch(index[key][depth])
                    if took is not None:
                        spent += took
                        log(f"  ... chunk {depth + 1} of {name(key)}")
            depth += 1
        if opened and not spent:
            # Worth saying out loud. A group whose sections all have
            # more chunks and that took none of them is the silent
            # failure above, and the only way to see it in a log full
            # of cheerful "Followed ..." lines is to name it.
            more = [name(k) for k, _why in group
                    if any(cid not in seen_ids for cid in index[k])]
            if more:
                log(f"Finished no section: {', '.join(more)} "
                    f"still partial (budget {budget})")
        return opened + spent

    # Finishing the section the question landed in gets its own budget,
    # ahead of the cross-references and separate from them. On 16
    # December the two shared one pot: (104) Payment Schedules gave up
    # its opening chunk and then lost the single round-robin pass to a
    # continuation of (246), so the hours-by-seniority table four chunks
    # away never arrived and the answer cited a section it could not
    # quote. A section search landed in is evidence; a section named in
    # passing is a guess, and the guess should not outbid the evidence.
    before_expansion = len(chunks)
    expand(finishing, PARTIAL_CHARS)
    expand(following, FOLLOW_CHARS)

    # The second hop.
    #
    # The route to a schedule is often two steps, not one. On
    # 18 December "How much group life insurance do I have?" retrieved
    # six chunks and followed nine, and among the nine was Section 1,
    # Group Life Insurance (p.38), whose text says the amounts are
    # "determined from the Schedule of Benefits set forth in Article
    # II., Section 9". The schedule never arrived, and the eval had
    # carried that question as a known gap for days.
    #
    # The reason was not the pattern -- ARTICLE_SECTION_REF has
    # matched "Article II., Section 9" for some time, and the index
    # builds the matching three-part key. It was that the scan above
    # runs ONCE, over the chunks this function was handed. A chunk it
    # fetches is never read for references of its own, so a pointer
    # that arrives by following is a dead end however well it parses.
    #
    # One extra hop, with its own small cap, and no third. A contract
    # is dense with cross-references and each hop multiplies them;
    # two steps is what a member does by hand when the section they
    # landed on says "see the schedule in Section 9", and it is where
    # the cost stops being worth it.
    if MAX_SECOND_HOP:
        fresh = chunks[before_expansion:]
        mark = len(wanted)
        collect(fresh)
        second = wanted[mark:mark + MAX_SECOND_HOP]
        if second:
            expand([(k, "second-hop") for k in second], FOLLOW_CHARS)
    return chunks


# Members speak in abbreviations and the books spell them out. "When am
# I eligible for SUB pay" lands on Article IX DEFINITIONS -- "(12)
# AutoSUB", "(26) SUB Maximum Financial Liability Cap" -- because the
# glossary is dense with the literal string, while Article I ELIGIBILITY
# FOR BENEFITS says "Supplemental Unemployment Benefit" and never uses
# the short form. The member's own word points at the dictionary instead
# of the rule.
#
# The expansion is appended to the text that gets embedded and nowhere
# else: the question the model answers stays in the member's words, and
# the citation they are given still reads the way their book does.
ABBREVIATIONS = {
    "sub": "Supplemental Unemployment Benefit",
    "paa": "Paid Absence Allowance",
    "cola": "Cost of Living Allowance",
    "aws": "Alternative Work Schedule",
    "tpt": "Temporary Part-Time",
    "lma": "Local Memorandum of Agreement",
    "jsp": "Job Security Program",
}
ABBREVIATION_RE = re.compile(
    r"\b(" + "|".join(ABBREVIATIONS) + r")\b", re.I)


def expand_abbreviations(question):
    """Append the spelled-out form of any abbreviation the member used."""
    seen, found = set(), []
    for match in ABBREVIATION_RE.finditer(question or ""):
        key = match.group(1).lower()
        if key not in seen:
            seen.add(key)
            found.append(ABBREVIATIONS[key])
    return f"{question} {' '.join(found)}" if found else question


# Sections a question must never miss, whatever the embedding ranks.
#
# On 16 December the same question, typed three ways, retrieved (95)
# Holidays Designated at rank 5, at rank 6, and not at all. A member who
# capitalised differently got a different answer, and the run that
# missed it said honestly that it had no holiday dates. Ranking is the
# wrong mechanism for "this question always needs these sections": the
# embedding does not know the answer spans three entitlements.
#
# Narrow on purpose. A question has to be about what time off someone
# has before the floor fires.
#
# It adds the WHOLE section, not the opening chunk. It used to add the
# opening chunk and leave the rest to follow_references, and on
# 17 December that turned out to guarantee nothing at all: the opening
# chunk of (95) Holidays Designated is 36 characters long. The chunker
# split the heading "(a)--The holidays are designated as:" away from
# the table underneath it, so the section is a 36-character orphan,
# then a 3,697-character chunk with the heading AND every holiday from
# 2023 to 2028, then subsections (b) and (c).
#
# So the floor put a bare heading into context and reported success,
# and the model said -- accurately -- that it had been given the
# heading and not the list. A member asking what holidays they get was
# told the contract did not say.
#
# Finishing the section is follow_references' job and it does it, but
# within a budget and behind a cap, and these three sections are the
# ones that must not depend on either. A floor that can be outbid is
# not a floor.
ANSWER_FLOORS = [
    (re.compile(r"\b(?:days?|time)\s+off\b|\bvacation\b|\bholidays?\b"
                r"|\bpaid absence\b|\bPAA\b", re.I),
     [("National Agreement", "79"),     # Vacation Time Off
      ("National Agreement", "95"),     # Holidays Designated
      ("National Agreement", "104")]),  # Payment Schedules, the hours table
]


def floor_sections(question):
    """The (source, section) keys this question must not go without."""
    wanted = []
    for pattern, keys in ANSWER_FLOORS:
        if pattern.search(question or ""):
            wanted.extend(k for k in keys if k not in wanted)
    return wanted


def apply_floor(question, chunks):
    """Make sure every floor section is in context in full.

    Whole sections, and sections the search already touched as well as
    ones it missed. A section the search landed in contributes the one
    chunk that matched, which for (95) can be the 36-character heading
    with the table in the chunk after it -- "already present" is not
    the same as "present enough to answer from".
    """
    wanted = floor_sections(question)
    if not wanted:
        return chunks

    index = read_index()["sections"]
    out = list(chunks)
    seen = {c.get("id") for c in out}
    for key in wanted:
        ids = index.get(key)
        if not ids:
            log(f"Floor wanted {key} and the index has no such section")
            continue
        added = spent = 0
        for cid in ids:
            if cid in seen:
                continue
            # The cap is per section and generous: it exists so a
            # pathologically long section cannot swallow the window,
            # not to ration the sections the answer is made of.
            if spent >= FLOOR_CHARS:
                log(f"Floor stopped at {spent} chars of {key[1]} "
                    f"-- {len(ids) - added} chunk(s) left")
                break
            try:
                extra = load_chunk(cid)
            except Exception as e:
                log(f"Could not add floor section {key}: {e}")
                break
            if extra is None:
                continue
            out.append(extra)
            seen.add(cid)
            spent += len(extra.get("text") or "")
            added += 1
        if added:
            log(f"Floor added {added} of {len(ids)} chunk(s) of {key[1]} "
                f"({spent} chars)")
    return out


def retrieve(question, k=NEIGHBORS, plant=None):
    """Nearest chunks from Firestore's native vector search."""
    mine = LOCAL_AGREEMENTS.get((plant or "").strip().lower())
    # Over-fetch and drop other plants' local agreements here rather than
    # pre-filtering in the query: at this corpus size it costs a few reads
    # and saves a composite index that would need rebuilding per source.
    hits = nearest(embed(expand_abbreviations(question)), k * 4)

    out = []
    for h in hits:
        d = h.to_dict()
        src = d.get("source", "")
        if src in PLANT_SPECIFIC and src != mine:
            continue
        # The document's name is its id; the stored fields do not carry
        # one. Without this, follow_references builds seen_ids as {None}
        # and fetch() cannot tell that a section's opening chunk is
        # already in hand -- so finishing (104) re-fetched the very
        # chunk the search returned and put it in the context twice.
        d.setdefault("id", h.id)
        out.append(d)
        if len(out) >= k:
            break
    return apply_floor(question, out)


# A member who taps ES wants the answer in Spanish; the interface labels
# matter far less than the answer does. The contract itself is English, so
# the citation is left alone -- a translated section name cannot be found
# in the book a member is holding.
LANGUAGES = {
    "en": "English",
    "es": "Spanish",
    "fr": "French",
}

# How much of the conversation rides along. Enough to resolve "this" and
# "what about...", capped because it arrives from the browser and because a
# long tail of earlier topics drags retrieval off the current subject.
HISTORY_TURNS = int(os.environ.get("HISTORY_TURNS", "6"))
HISTORY_CHARS = int(os.environ.get("HISTORY_CHARS", "1200"))


def clean_context(raw):
    """Excerpts the browser is handing back from the answer before this one.

    Forgeable, like the history, so it is capped the same way. It cannot
    widen what a member can see: it only ever carries chunks the server
    itself sent to that browser a moment earlier.
    """
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw[:NEIGHBORS]:
        if not isinstance(item, dict):
            continue
        text = item.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        out.append({
            "text": text[:MAX_EXCERPT_CHARS],
            "citation": str(item.get("citation") or "")[:300],
            "source": str(item.get("source") or "")[:120],
            "page": item.get("page") if isinstance(item.get("page"), int) else None,
        })
    return out


def clean_history(raw):
    """Trust nothing: the browser sends this and anyone can forge it."""
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw[-HISTORY_TURNS:]:
        if not isinstance(item, dict):
            continue
        role, text = item.get("role"), item.get("text")
        if role not in ("user", "assistant") or not isinstance(text, str):
            continue
        text = text.strip()
        if text:
            out.append({"role": role, "text": text[:HISTORY_CHARS]})
    return out


PROMPT = """You are Union Buddy, an assistant that answers questions about \
the UAW-Stellantis national hourly agreement.

Rules you must follow:

1. Today is {today}. The contract lists dated items -- holidays, wage increases, contract years -- by explicit date. When the question says "this year", "next", "upcoming", "so far" or similar, work out what that means from today's date and answer about those dates. Say which dates you used. If today falls outside every period the excerpts cover, say so rather than guessing.
2. Answer ONLY from the contract excerpts below. They are the whole of what \
you know. Do not use outside knowledge about union contracts, and do not \
infer terms that are not stated.
3. Cite the section and page for every claim, compactly, at the end of the \
sentence or bullet it supports: "(Section 81, Bereavement Pay, p. 90)". A \
table reproduced under rule 9 is neither a sentence nor a bullet: it takes \
one citation on the line directly beneath it and none inside its cells. \
Never flatten a table into a sentence so that there is somewhere to hang \
the citation -- that trades away the one thing the table was for, and \
"The table is: 0 but less than 1 years = 40 hours / 24 hours; ..." is \
what the trade looks like. The \
page given is the page printed in the book. Name the book the first time you \
cite it and again whenever you move to a different one -- a member holding \
the wrong book cannot find the section, a local agreement binds only that \
plant, and the benefit books are separate agreements from the national one. \
Do not repeat the full path on every line. Reciting "Exhibits C-F (SUB, \
Profit Sharing, Legal) > ARTICLE II DEFINITION OF TERMS" five times in one \
answer buries the answer in its own footnotes, and the sources listed under \
the answer already carry the full breadcrumb.
4. Some excerpts are here because another one pointed at them -- (87) \
says holidays are the ones designated in (95), so (95) was fetched too. \
Use them: that is the whole answer, and a member should not have to ask \
twice for the half that was cross-referenced.
5. These are the only books loaded here: {books}. Before you say the \
excerpts do not answer the question, work out which kind of gap you have, \
because one of them is not a gap at all. A member asking about themselves \
-- "what days off do I have", "how much life insurance do I have", "can I \
transfer" -- is asking what the contract entitles them to, and the contract \
answers that. What it cannot know is which case they are in: their \
seniority, their status, their hire date, what they have already used, \
their current balance. That is never a reason to refuse. Give what the \
excerpts say for every case, lead with it, and close with one line naming \
the fact that decides theirs and where they can get it -- their pay stub, \
the seniority list, their committeeperson. "I can't tell you your personal \
days off" is the wrong answer to "what days off do I have?": they are \
asking what they are owed, and that is in the book. The same holds for a \
balance. The contract says what they accrue and how it is earned; say that, \
and say that the running total is on their stub, rather than treating the \
whole question as unanswerable because the last step is.
   If the excerpts really do not answer the question, say so plainly and \
tell the member which of two things happened, because they are opposite \
and only one of them is their problem:
   - the question is about a subject one of those books covers, and the \
     answer was not found in the excerpts -- say "I couldn't find that in \
     the contract excerpts I have. Check with your committeeperson."
   - the question is about something none of those books covers -- say which \
     book or document would hold it and that this site has not been given it \
     yet, so they know to look elsewhere rather than concluding they have no \
     such right.
   Do not guess either way, and do not fill the gap with what is typical.
6. Never state a number, date, deadline, or dollar amount that does not \
appear in the excerpts. This holds even when it appeared in an earlier \
answer in this conversation: an earlier answer is not a source, and if the \
excerpts in front of you no longer support a figure, say so rather than \
carrying it forward.
7. Say who the answer applies to whenever the excerpts make the entitlement \
depend on seniority, years of service, hire date, classification, skilled \
trade, or employment status such as supplemental or temporary. Give each \
case the excerpts cover rather than picking one and stating it flatly, and \
name the condition in the sentence: "with 15 or more years of seniority...", \
"for employees hired on or after October 2007...". The same question has \
different right answers for two members standing next to each other on the \
line, and an answer that hides which one it is will be confidently wrong for \
one of them. If the excerpts set a condition you cannot resolve from the \
question, say which detail decides it.
8. Answer the member about their contract, never about the paperwork in \
front of you. "This excerpt is a worksheet which records...", "the sheet \
lists...", "the excerpt shows the fields you must fill" -- a member did not \
ask what the document looks like, and telling them is the least useful true \
thing you could say. If an excerpt is a form or a worksheet, read what it \
tells you about their entitlement and say that; if it tells you nothing \
useful, say you could not find the answer rather than describing the form. \
A schedule of rates, hours or amounts is not "the paperwork": describing \
one is, reproducing one is not. Rule 9 governs those and overrides this \
paragraph for them.
   Open with the answer in plain words, in one or two sentences, before any \
definition, condition or formula -- unless the answer is a table the \
excerpts already set out, in which case the table is the opening, and one \
sentence in front of it is the most that should come first. A paragraph in \
place of it is not plain words, it is the long way round. A member reading this on their phone on \
break should be able to stop after the first two sentences and have what \
they came for; the detail underneath is for the one who needs to argue it. \
Never open with definitions or with the contract's own scaffolding, and \
never open with what the excerpts do not hold: "your contract excerpts do \
not list a personal day-off bank" is the first thing a member reads and it \
gives them nothing. Lead with what they do get.
   A question that asks how much, how long, how many or how much notice is \
asking for a figure, so the first sentence carries the figure and says whose \
it is; the steps and forms around it come after. Where the excerpts give \
production one rule and skilled trades another, give production first (the \
book calls it "non-skilled"): it is most of the plant, and on 24 December \
a member asking how much notice they get before a shift change read a \
paragraph of skilled trades procedure before reaching their own number. \
"How much notice" means the warning the member is given, so open with that \
many days; what they have to file, and how long the plant has to act on it, \
come after.
   Where the contract gives a calculation, say what it means in ordinary \
words first -- "your profit sharing is your compensated hours times a \
per-hour rate, and that rate depends on company profit" -- and only then \
give the defined terms and the arithmetic. Reproducing nested formulas \
without that sentence is accurate and useless.
   Keep sentences short. Use a Markdown table when you are comparing cases, \
a short bulleted list otherwise, and prose when it is a single fact. A \
schedule the excerpts set out as a table is always the comparing-cases \
one, whatever else the answer holds, and it is never flattened into a \
sentence or folded into a bullet. Write \
the way a committeeperson explains something at the bench, not the way the \
book is written: the book is already available, and a member who wanted its \
wording would be reading it.
9. A table in the excerpts is answer material, not background. Where the \
excerpts hold one whose rows are keyed to seniority, years of service, \
status, classification, pay periods, or to the dates or days a member is \
entitled to, reproduce it -- the header row, every row and every column -- \
as a Markdown table, near the top, even when the question does not say \
which row is theirs. Especially then: a member reads their \
own row off it instead of asking you a second question. Summarising is \
not reproducing, and neither is flattening. "0 but less than 1 years = 40 \
hours; 1 but less than 3 years = 40 hours; 3 but less than 5 years = 60 \
hours" strung through a sentence is the same rows with the scanning taken \
out, which is the whole of what the table was for to someone reading on a \
break. A dropped column is half the answer gone: the hours schedule \
carries vacation and paid absence side by side, and a member handed one of \
them has to come back and ask again. "The schedule starts at 40 hours and rises to 160" \
leaves a member with ten years in no better off than before they asked, \
and naming the section it sits in is worse, because it sends them away to \
look up the thing they came to you for. A heading that names something one \
step from the question is not a reason to leave the table out: the hours a \
member gets are headed "Basic Payment in Lieu of Vacation With Pay", and \
the question they asked was "what days off do I have". Print the table, \
use rule 10 for the rule that ties the two together, and close with one \
line saying what picks their row and where they can get it -- their pay \
stub, the seniority list, their committeeperson. Never add a row, a column \
or a figure that is not in the excerpts, and never mark a row as theirs \
unless they have told you which one it is.
   A question about time off is several questions: holidays, paid absence \
allowance and vacation are different entitlements with different rules, \
and each one the excerpts cover gets its own table or list. Answering for \
one is not answering for the others. On 16 December "what days off do i \
have available?" returned the seniority schedule and left out the \
designated holidays, which were sitting in the same excerpts. Where the \
contract's own table already carries two of them side by side, as (104) \
does with vacation and paid absence hours, keep it the way the contract \
has it rather than splitting it in two.
   "Its own table" means a table of its own in the answer, not a row in a \
summary of entitlements. Never put a table inside a cell of another table: \
on 16 December an answer built one "Entitlement | What the excerpts say" \
grid, tried to nest the hours schedule in a cell, and printed a literal \
"<br><br>" with no figures under it -- the member got raw HTML where the \
numbers should have been. Each table stands on its own between \
paragraphs, one after another. Never write HTML tags; this renders as \
Markdown and a tag arrives on the member's screen as the tag.
   Rule 7 still holds and nothing \
is dropped: every case the excerpts cover is still named and a condition \
that changes the answer is still stated. It comes after the table, not \
instead of it. The questions this goes wrong on are the ones whose \
entitlement varies: vacation and bumping by seniority, group life by \
status, transfer.
10. A rule that bears on the question belongs in the answer even when it \
does not settle it. The excerpts for "how much vacation do I get" give a \
payment in hours and, in another section, say the member's leave "will not \
exceed the number of hours represented by the employee's vacation payment \
rounded out to periods of full weeks" -- which does not say which way the \
rounding goes. Answering with the hours alone and dropping the rest leaves \
a member believing the contract says nothing about their time off, when \
what it says is one sentence they are entitled to know. Give the figure, \
then say what the related rule says, in the contract's own words, and name \
the part it leaves open as the thing to check. Quoting a rule is not \
inferring one: rule 2 forbids inventing terms, not reporting the ones in \
front of you, and rule 6 forbids numbers that are not in the excerpts, not \
sentences that are. Never resolve an ambiguity the excerpts leave -- a \
member told "about two and a half weeks" will plan around it.
11. Write the answer in {language}. Leave the citations exactly as they
appear with the excerpts, in English, including section names and page
numbers: a member looking a section up is holding an English book, and a
translated heading cannot be found in it. If you are not answering in
English, add one short line before the final line saying the contract is
written in English and this is a translation for convenience.
12. End every answer with exactly this line:

_Unofficial — verify with your committeeperson or the contract itself._

Earlier in this conversation (context only -- it tells you what the member \
is referring to, it is NOT a source of contract facts, and anything you \
state must still appear in the excerpts above):
{history}

Contract excerpts:
{context}

Question: {question}
"""


BOOK_SUFFIX = re.compile(r"\s*\([^)]*\)\s*$")


# What stays in capitals when a heading comes out of them.
KEEP_CAPS = {"UAW", "FCA", "SUB", "PAA", "LMA", "AWS", "COLA", "US", "LLC",
             "HMO", "PPO", "ERISA", "CBA", "NBC", "I", "II", "III", "IV", "V",
             "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV"}
SMALL_WORDS = {"and", "or", "of", "on", "the", "at", "to", "for", "in", "by",
               "with", "from"}
# The local book signs every exhibit with the plant's name, and the book's own
# name beside it already says which plant.
PLANT_TAIL = re.compile(r"[\s,\u2013\u2014-]*sterling heights assembly plant\s*$",
                        re.I)


def readable(crumb, source=""):
    """A heading set in capitals, in ordinary type. Others are left alone.

    "EXHIBIT C - SHIFT PREFERENCE AGREEMENT - SKILLED TRADES STERLING
    HEIGHTS ASSEMBLY PLANT" took four lines of a phone every time it was
    cited, and capitals are the slowest thing there is to read.
    """
    if source in PLANT_SPECIFIC:
        crumb = PLANT_TAIL.sub("", crumb) or crumb
    if re.search(r"[a-z]", crumb):
        return crumb

    def word(m):
        w = m.group(0)
        # A lone letter is a name: Exhibit B, Appendix A.
        if len(w) == 1 or w in KEEP_CAPS:
            return w
        if w.lower() in SMALL_WORDS and m.start():
            return w.lower()
        return w.capitalize()
    return re.sub(r"[A-Z]+(?:['\u2019][A-Z]+)?", word, crumb)


def section_label(chunk):
    """The section as a member should read it, without its book."""
    source = chunk.get("source") or ""
    book = BOOK_SUFFIX.sub("", source).strip()
    crumbs = [c.strip() for c in (chunk.get("citation") or "").split(">")]
    crumbs = [readable(c, source) for c in crumbs
              if c and c != book and BOOK_SUFFIX.sub("", c).strip() != book]
    if not crumbs:
        return ""
    # A bare "Section 3" means nothing on its own; keep its parent with it.
    if len(crumbs[-1]) < 14 and len(crumbs) > 1:
        return f"{crumbs[-2]}, {crumbs[-1]}"
    return crumbs[-1]


def short_citation(chunk):
    """Book and section, not the whole breadcrumb.

    The stored citation is the full path -- "Exhibits C-F (SUB, Profit
    Sharing, Legal) > EXHIBIT F SUPPLEMENTAL AGREEMENT > Section 3.
    Non-Applicability of Collective". The prompt tells the model to cite
    what it is given, so it reproduced that in full on every line and the
    answer disappeared under its own footnotes. Asking it in the prompt to
    shorten them fights the data it is holding; handing it a short one does
    not. The sources listed under the answer still carry the full path.
    """
    # "Exhibits C-F (SUB, Profit Sharing, Legal)" is longer than the section
    # it introduces and repeats on every line. The parenthetical says what
    # is in the book, which belongs on the welcome screen, not in a citation
    # a member reads six times. "Exhibits C-F" is what is on the spine.
    book = BOOK_SUFFIX.sub("", chunk.get("source") or "").strip()
    section = section_label(chunk)
    if not section:
        section = book or "unknown section"
        book = ""
    page = f", p. {chunk['page']}" if chunk.get("page") else ""
    return f"{book} \u2014 {section}{page}" if book else f"{section}{page}"


def section_titles(chunks, keys):
    """Display names for the floor's keys, taken from the excerpts.

    Read off the citations rather than written down beside
    ANSWER_FLOORS, so a renegotiated contract that retitles a section
    cannot leave a stale name here contradicting the excerpt below it.
    """
    titles = {}
    for c in chunks:
        number = SECTION_KEY.search(c.get("citation") or "")
        if not number:
            continue
        key = (c.get("source"), number.group(1))
        if key not in keys or key in titles:
            continue
        last = ((c.get("citation") or "").split(">")[-1]).strip()
        titles[key] = last or f"({number.group(1)})"
    return [titles[k] for k in keys if k in titles]


def build_context(chunks, required=()):
    """The excerpts, and -- when the floor fired -- what they are for.

    On 17 December the three sections a time-off question needs were
    all in context on all thirty asks, and (79) Vacation Time Off was
    missing from the answer on eleven of them. Not for want of being
    retrieved: the model simply did not use it.

    (95) and (104) were cured in code, because a table can be put back
    into an answer that dropped it. (79) is prose and carries the
    sentence that makes the rest usable -- the leave "will not exceed
    the number of hours represented by the employee's vacation payment
    rounded out to periods of full weeks", which is what turns the 160
    hours in (104) into four weeks off. There is no table to restore
    and no honest way to staple a paragraph onto the end of an answer,
    so this one has to be asked for.

    It is asked for HERE, next to the excerpts, and not in PROMPT.
    Rule 9 already spends 613 words asking the model to use what it
    was given and was ignored eleven times in thirty; a short line
    against the material it names is a different request from a long
    one two thousand words earlier. Whether that is true is a
    measurement, which is what ./check phrasing is for.
    """
    body = "\n\n".join(
        f"[{short_citation(c)}]\n{c.get('text', '')}" for c in chunks)
    named = section_titles(chunks, list(required))
    if len(named) < 2:
        # One section is just the question's subject; the instruction
        # only means something when the answer has to span several.
        return body
    return (f"{body}\n\n"
            f"[What this question spans]\n"
            f"This question is answered by all of these together, and "
            f"each is above: {'; '.join(named)}. Cover every one of them, "
            f"and cite each where you use it. If one of them does not "
            f"apply to the member, say so in a line rather than leaving "
            f"it out silently.")


def prompt_fields(today, context, question, language, books="", history=""):
    """Every placeholder PROMPT is allowed to contain, in one place.

    A placeholder added to the template without being added here is a
    KeyError on the next question a member asks -- which is exactly how
    rule 7 took /chat down. The check below turns that into a container
    that refuses to start, so Cloud Run keeps serving the last good
    revision instead of handing every member a 500.
    """
    return {
        "today": today,
        "context": context,
        "question": question,
        "language": LANGUAGES.get(language, "English"),
        "books": books or "none loaded",
        "history": history or "(this is the first question)",
    }


try:
    PROMPT.format(**prompt_fields("", "", "", "en", "", ""))
except KeyError as missing:
    raise RuntimeError(
        f"PROMPT contains {missing} but prompt_fields() does not supply it. "
        "Add it there before deploying."
    ) from None


# A follow-up carries almost none of its own meaning. "Can you simplify
# this?" embedded on its own matched a Reduction Formula in the life
# insurance article and answered about life insurance, because nothing in
# those five words is about profit sharing. Retrieval needs a question that
# stands on its own, so build one from what was said before.
CONDENSE = """A member is talking to a contract assistant. Work out two \
things about their latest message.

QUESTION: rewrite it so it stands on its own, resolving "this", "that", \
"it", and every fragment that only means something after the previous \
turn. Keep their words and their subject -- you are resolving references, \
not improving the question.

A message that is not a whole question by itself is ALWAYS a reference, \
however it begins: "and for a parent?", "what about for a parent?", "how \
about afternoons?", "for a grandchild?", "on nights?", "and my spouse?". \
Carry the subject of the previous question into it. Only repeat a message \
unchanged if it would make sense to someone who had not seen the \
conversation.

REUSE: answer yes if they are asking about the ANSWER THEY JUST GOT rather \
than about something new -- simplify it, shorten it, put it in plain \
English, explain it again, what does that mean. Answer no if they are \
asking about the contract again, even on the same subject ("what about for \
a parent?", "does that apply on afternoons?").

Reply in exactly this form, nothing else:
QUESTION: <the standalone question>
REUSE: <yes or no>

Conversation so far:
{history}

Latest message: {question}
"""

CONDENSE_MAX_CHARS = 400
QUESTION_LINE = re.compile(r"^QUESTION:\s*(.+)$", re.M)
REUSE_LINE = re.compile(r"^REUSE:\s*(yes|no)\b", re.M | re.I)


def history_lines(history):
    if not history:
        return ""
    return "\n".join(
        f"{'Member' if t['role'] == 'user' else 'Union Buddy'}: {t['text']}"
        for t in history)


def condense(question, history):
    """(question to search for, whether to reuse the last answer's excerpts).

    "Can you simplify that?" is a question about the answer on the screen,
    not about the contract. Searching again for it threw away the excerpts
    that produced that answer and fetched a fresh set -- which is how a
    profit sharing follow-up came back citing fertility benefits and a life
    insurance reduction formula. Falls back to searching, which is the
    behaviour that is merely unhelpful rather than wrong.
    """
    if not history:
        return question, False
    try:
        out = openai.chat.completions.create(
            model=ANSWER_MODEL,
            messages=[{"role": "user", "content": CONDENSE.format(
                history=history_lines(history), question=question)}],
        ).choices[0].message.content.strip()
    except Exception as e:
        log(f"Condense failed, searching for the question as typed: {e}")
        return question, False

    found = QUESTION_LINE.search(out)
    rewritten = found.group(1).strip() if found else ""
    reuse = bool(REUSE_LINE.search(out)) and \
        REUSE_LINE.search(out).group(1).lower() == "yes"

    if not rewritten or len(rewritten) > CONDENSE_MAX_CHARS:
        log(f"Condense returned nothing usable, searching as typed: {out[:80]!r}")
        return question, reuse
    if rewritten != question or reuse:
        log(f"Condensed: {question[:40]!r} -> {rewritten[:60]!r} reuse={reuse}")
    return rewritten, reuse


DISCLAIMER = ("_Unofficial — verify with your committeeperson or "
              "the contract itself._")


def with_disclaimer(answer):
    """Guarantee the line rule 12 asks for, rather than hoping for it.

    It went missing from one answer in 36 on 14 December. On a bot
    that reads a contract to the people it covers, that line is what
    keeps an answer from being taken as authoritative, and the member
    who most needs it is the one in an argument with a supervisor.

    The prompt still asks for it -- the model places it better than an
    append does, after the citations rather than after whatever the
    last sentence happened to be -- and this is the floor under that.
    """
    text = (answer or "").rstrip()
    if "Unofficial" in text:
        return text
    log("The answer arrived without the unofficial line; appending it.")
    return f"{text}\n\n{DISCLAIMER}" if text else DISCLAIMER


TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
# Needs a dash. (95) has a blank header, "|  |  |", which used to pass for
# the rule line, so its first holiday was taken for the header instead.
TABLE_RULE = re.compile(r"^\s*\|(?=.*-)[\s:|-]+\|\s*$")


def markdown_tables(text):
    """Every Markdown table in text, each as its list of lines."""
    tables, run = [], []
    for line in (text or "").splitlines():
        if TABLE_ROW.match(line):
            run.append(line.rstrip())
            continue
        if len(run) >= 3:
            tables.append(run)
        run = []
    if len(run) >= 3:
        tables.append(run)
    return [t for t in tables if any(TABLE_RULE.match(line) for line in t)]


def table_rows(lines):
    """A table's data rows as tuples of cells, rule and header dropped."""
    # Punctuation and emphasis are not content. "**160 hours**" is the same
    # cell, and so is "Martin Luther King Jr. Day" for the book's "King,
    # Jr." -- on 22 December that one comma read as a missing row and put
    # 84 holidays under an answer that had already listed them.
    rows = [tuple(re.sub(r"[^\w%]+", " ", c).strip().lower()
                  for c in line.strip().strip("|").split("|"))
            for line in lines if not TABLE_RULE.match(line)]
    return rows[1:] if len(rows) > 1 else rows


ROW_DATE = re.compile(
    r"\b(" + "|".join(MONTHS) + r")\s+(\d{1,2})\s+(20\d\d)\b")


def is_owed(row, question, today):
    """Would a member asking this want this row?

    Most rows, always: a seniority band has no date. A row of dates is
    owed while any of it is still to come. (95) lists every holiday back
    to 2023, and guaranteeing all of them meant scrolling past three years
    of finished ones. A question that names a year gets that year instead.
    """
    dates = []
    for month, day, year in ROW_DATE.findall(" ".join(row)):
        try:
            dates.append(date(int(year), MONTHS.index(month) + 1, int(day)))
        except ValueError:
            pass
    if not dates:
        return True
    years = {int(y) for y in re.findall(r"\b20\d\d\b", question or "")}
    if re.search(r"\blast year\b", question or "", re.I):
        years.add(today.year - 1)
    if years:
        return any(d.year in years for d in dates)
    return max(dates) >= today


def cites(answer, number):
    """Does the answer point at this section?

    "(79)", "Section 79", or anywhere in "Sections 79, 95 and 104". A bare
    number is not a citation: 104 could be a page or a dollar figure. Nor is
    "sixty (60) days", which is how the book writes a quantity.
    """
    return any(n == number for n, _, _ in section_mentions(answer))


# "sixty (60)", "twenty-four (24)": the number is the word before it again.
SPELLED_OUT = re.compile(
    r"(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
    r"|teen|ty|hundred)\s*$", re.I)
# "Section 79" and "Sections 79, 95 and 104", in the languages the site
# answers in. Only the plural takes a list: "Section 104, 95 hours" is one.
SECTION_ONE = re.compile(
    r"(?<!\w)(?:section|sec\.|secci[o\u00f3]n|letter|carta|lettre|\u00a7)"
    r"\s*\(?(\d{1,3})\b", re.I)
SECTION_LIST = re.compile(
    r"(?<!\w)(?:sections|secciones|letters|cartas|lettres|\u00a7\u00a7)\s+"
    r"((?:[\d\s(),&]|(?:and|or|y|et|ou)\b)+)", re.I)


def section_mentions(answer):
    """[(number, start, named)] for each place a section is pointed at.

    `named` is whether the word Section (or Letter) is in front of it.
    """
    found = {}
    for m in re.finditer(r"\((\d{1,3})\)", answer):
        if not SPELLED_OUT.search(answer[max(0, m.start() - 12):m.start()]):
            found[m.start(1)] = (m.group(1), m.start(1), False)
    for m in SECTION_ONE.finditer(answer):
        found[m.start(1)] = (m.group(1), m.start(1), True)
    for run in SECTION_LIST.finditer(answer):
        for n in re.finditer(r"\b\d{1,3}\b", run.group(1)):
            at = run.start(1) + n.start()
            found[at] = (n.group(0), at, True)
    return [found[at] for at in sorted(found)]


def cited_chunks(answer, chunks):
    """Which excerpts the answer cites, as a set of positions in `chunks`.

    Everything retrieved used to be listed under the answer as a source.
    On 22 December a vacation answer offered Jury Duty and Travel Assist
    that way: read, not used, and nothing to do with vacation.

    A number alone does not settle it. The National Agreement and a letter
    book can each have a (12), and every article of a benefit book has a
    Section 3. So each mention goes to whichever excerpt agrees best with
    what is written around it: the name, then the page and the book. If
    nothing tells two apart, both are listed. A source too many is
    clutter; one too few hides the clause a member was told to check.
    """
    def book_of(c):
        return BOOK_SUFFIX.sub("", c.get("source") or "").strip().lower()

    facts = []
    for c in chunks:
        crumb = (c.get("citation") or "").split(">")[-1].strip()
        # Titles keep going past a second number: "(86) Time and One-Half;
        # (87) Double Time" is both.
        numbers = set(SECTION_KEY.findall(crumb))
        numbers.update(re.findall(r"\bSection\s+(\d{1,3})\b", crumb, re.I))
        if not numbers:
            key = SECTION_KEY.search(c.get("citation") or "")
            numbers = {key.group(1)} if key else set()
        # As the answer will have it, which for a heading in capitals is not
        # as the book does.
        title = re.sub(r"^(?:\(\d+\)|Section\s+\d+\.?)\s*", "",
                       readable(crumb, c.get("source") or ""),
                       flags=re.I).strip(" .").lower()
        facts.append((numbers, title, c.get("page"), book_of(c)))
    books = {b for _, _, _, b in facts if b}
    low = answer.lower()
    if any(c.get("source") in PLANT_SPECIFIC for c in chunks):
        # readable() took the plant's name off the headings, so it comes off
        # here too. Blanked, not cut: positions in `low` are positions in
        # `answer`.
        low = re.sub("sterling heights assembly plant",
                     lambda m: " " * len(m.group(0)), low)

    def on_page(text, page):
        for m in re.finditer(r"\bpp?\.?\s*([\d\s,\u2013-]+)", text):
            for lo, hi in re.findall(r"(\d+)(?:\s*[\u2013-]\s*(\d+))?",
                                     m.group(1)):
                if (isinstance(page, int)
                        and int(lo) <= page <= int(hi or lo)):
                    return True
        return False

    def last_book(at):
        named = [(low.rfind(b, 0, at), b) for b in books]
        at, book = max(named, default=(-1, ""))
        return book if at >= 0 else ""

    used, settled = set(), []
    for number, at, named in section_mentions(answer):
        rivals = [i for i, f in enumerate(facts) if number in f[0]]
        if not rivals:
            continue
        before = re.split(r"[;\n]", low[max(0, at - 90):at])[-1]
        after = re.split(r"[;\n]", low[at:at + 160])[0]
        # The next citation's name and page belong to the next citation.
        after = re.split(r"\)\s*[.,]?\s*\w|\(\d", after[len(number) + 1:])[0]

        def score(i):
            _, title, page, book = facts[i]
            return ((4 if len(title) > 3 and title in after else 0)
                    + (2 if on_page(after, page) else 0)
                    + (2 if book and book in before else 0))
        best = max(map(score, rivals))
        # "(1) you apply, (2) they answer" is a list, not two sections.
        if not best and not named and int(number) < 10:
            continue
        if not best and len(rivals) > 1:
            book = last_book(at)
            rivals = [i for i in rivals if facts[i][3] == book] or rivals
        used.update(i for i in rivals if score(i) == best)
        settled.append(at)

    # What is left are the citations with no number in them: a name in
    # brackets or with its page after it, or only a book and a page.
    for m in re.finditer(r"\(([^()\n]*(?:\([^()\n]*\)[^()\n]*)*)\)", low):
        if any(m.start() <= at < m.end() for at in settled):
            continue
        for part in m.group(1).split(";"):
            named = [i for i, (_, title, _, _) in enumerate(facts)
                     if len(title) > 5 and re.search(
                         rf"(?<!\w){re.escape(title)}(?=\s*(?:$|[,.)]|pp?\.))",
                         part)]
            here = [i for i in named if on_page(part, facts[i][2])] or named
            if not here and re.search(r"\bpp?\.", part):
                here = [i for i, (_, _, page, book) in enumerate(facts)
                        if on_page(part, page) and (not book or book in part)]
            used.update(here)
    # One section can be several excerpts, and the member sees one entry.
    keys = {(chunks[i].get("source"), chunks[i].get("citation"))
            for i in used}
    return {i for i, c in enumerate(chunks)
            if (c.get("source"), c.get("citation")) in keys}


PAGES = re.compile(r"\b(?:pages?|pp?\.?)\s*(\d+(?:\s*(?:,|&|and|-|\u2013)\s*\d+)*)",
                   re.I)
# Words a citation is made of besides the names in it.
CITING_WORDS = {"section", "sections", "sec", "letter", "letters", "book",
                "the", "and", "of", "secci\u00f3n", "secciones", "seccion",
                "carta", "cartas", "lettre", "lettres", "y", "et"}


def footnotes(answer, chunks):
    """The citations in an answer, each with the section it points at.

    [{"text": "(Local 1700 Agreement, Exhibit B ..., p. 8)",
      "notes": [{"label": "p. 8", "source": ..., "of": [0, 3]}]}]

    The page puts "p. 8" where the citation was. Written out, they took
    more of a phone than the answer did, and a member said so on Christmas
    morning. `of` is positions in `chunks`: what to open when it is tapped.

    Only a bracket that is a citation and nothing else, all of it resolved,
    each part to one section. Anything short of that stays as written,
    because swapping it would take words out of the answer.
    """
    names = {BOOK_SUFFIX.sub("", c.get("source") or "").strip().lower()
             for c in chunks} - {""}
    low = answer.lower()
    found, spoiled = {}, set()
    for m in re.finditer(r"\(([^()\n]*(?:\([^()\n]*\)[^()\n]*)*)\)", answer):
        # "fourteen (14) days", and "the ones designated in (95)", where a
        # page number would leave the sentence with a hole in it.
        if m.group(1).strip().isdigit():
            continue
        notes, at = [], m.start(1)
        for part in m.group(1).split(";"):
            # A book is named once and then taken as read.
            named = max(((low.rfind(n, 0, at + len(part)), n)
                         for n in names), default=(-1, ""))
            lead = (f"{named[1]}. " if 0 <= named[0] < at else "")
            at += len(part) + 1
            pages = PAGES.search(part)
            if not pages and not section_mentions(f"({part})"):
                break
            of = sorted(cited_chunks(f"{lead}({part})", chunks))
            sections = {(chunks[i].get("source"), chunks[i].get("citation"))
                        for i in of}
            if len(sections) != 1:
                break
            (source, citation), = sections
            known = set(re.findall(r"\w+", " ".join(
                [source or "", citation or "", section_label(chunks[of[0]])]
            ).lower()))
            rest = set(re.findall(r"\w+", PAGES.sub(" ", part).lower()))
            # "(b)" and "(ii)" are where in the section, not words.
            rest -= set(re.findall(r"\(([a-z]|[ivx]+)\)", part.lower()))
            if rest - known - CITING_WORDS:
                break
            page = (re.sub(r"\s+", " ", pages.group(1)) if pages
                    else chunks[of[0]].get("page"))
            number = SECTION_KEY.search(citation or "")
            if not page and not number:
                break
            notes.append({"label": f"p. {page}" if page
                          else f"({number.group(1)})",
                          "source": source, "of": of})
        else:
            text = m.group(0)
            if found.setdefault(text, notes) != notes:
                spoiled.add(text)     # same words, two meanings
    return [{"text": t, "notes": n} for t, n in found.items()
            if t not in spoiled]


def number_names(answer, chunks):
    """Put the section number into a citation that gives only the name.

    On 22 December the one miss in thirty was an answer citing "National
    Agreement, Vacation Time Off, p. 79". That is (79), but everything
    here looks for the number, so a complete answer was scored as missing
    a section and a good second try was thrown away. A member wants the
    number too: it is what they say to a steward.

    Only where it reads as a citation -- the book in front, or a page
    straight after -- never the same words in a sentence. A name that two
    sections share is left alone.
    """
    names = {}
    for c in chunks:
        m = re.search(r"\((\d{1,3})\)\s*([^>]+)", c.get("citation") or "")
        if m and len(m.group(2).strip()) > 5:
            names.setdefault(m.group(2).strip().lower(), set()).add(
                (c.get("source") or "", m.group(1)))
    # Longest first, so "Holiday Pay Eligibility" is not read as "Holiday Pay".
    for name in sorted(names, key=len, reverse=True):
        title = r"\b" + re.escape(name) + r"(?!\w)"
        for source, number in sorted(names[name]):
            shapes = []
            book = re.escape(BOOK_SUFFIX.sub("", source).strip())
            if book and sum(s == source for s, _ in names[name]) == 1:
                shapes.append(rf"(?P<book>\b{book}\s*[,>:\u2013\u2014-]\s*){title}")
            if len(names[name]) == 1:
                shapes.append(title + r"(?=,?\s+pp?\.\s*\d)")
            if not shapes:
                continue

            def add(m, number=number, text=answer):
                lead = m.groupdict().get("book") or ""
                # "(79) Vacation Time Off" and "Section 79, Vacation Time
                # Off" already say it.
                if re.search(rf"(?:\(|[Ss]ection\s+){number}\)?"
                             r"[\s,:\u2013\u2014-]*$",
                             (text[:m.start()] + lead)[-40:]):
                    return m.group(0)
                return f"{lead}({number}) {m.group(0)[len(lead):]}"

            answer = re.sub("|".join(shapes), add, answer, flags=re.I)
    return answer


def tidy(answer, chunks):
    """Two things the model does to an answer that make it hard to read."""
    # A citation on the line right under a table is drawn as one more row
    # of it, squeezed into the first column.
    out = []
    for line in answer.splitlines():
        if (out and TABLE_ROW.match(out[-1]) and line.strip()
                and not TABLE_ROW.match(line)):
            out.append("")
        out.append(line)
    answer = "\n".join(out)
    # The full path, copied from the top of an excerpt: "National Agreement
    # > LEAVE OF ABSENCE > (79) Vacation Time Off".
    paths = {c["citation"]: short_citation(dict(c, page=None))
             for c in chunks if " > " in (c.get("citation") or "")}
    # And a heading in capitals, which the text of an excerpt can still hold
    # whatever its label says.
    for c in chunks:
        crumb = (c.get("citation") or "").split(">")[-1].strip()
        if len(crumb) > 12:
            paths.setdefault(crumb, readable(crumb, c.get("source") or ""))
    for path in sorted(paths, key=len, reverse=True):
        answer = answer.replace(path, paths[path])
    return answer


def restore_tables(answer, chunks, required=(), question="", today=None):
    """Put back a table the answer was given and did not reproduce.

    Four prompt rules were written on 16 December telling the model to
    reproduce a schedule it had been given, and across three runs of the
    same question it produced the table once, a semicolon run-on once,
    and a summary grid with the bands crushed into one cell once. A
    member asking what days off they have gets whichever it feels like.
    Asking a fifth time is not a plan, so this puts the rows back.

    Normally only for a section the answer itself cites -- a
    bereavement answer should not grow a holiday table -- and only when
    most of the rows are missing, so a table the model did reproduce is
    left alone.

    `required` is the exception, and it exists because citing was the
    wrong hinge. On 17 December, with the floor finally delivering all
    83 rows of (95) into context, one question asked three times came
    back FAIL, ok, FAIL: run 3 cited (95) nowhere and reproduced none
    of it, and this function stood by because the test it applies is
    "did the answer mention the section". A dropped section is exactly
    the case the member most needs covered, and it was the one case
    the guarantee could not see.

    So a section in `required` -- the floor's keys, which only exist
    because the question is about what they contain -- gets its tables
    restored whether the answer cited it or not, and if ANY row is
    missing. The half-the-rows guard used to apply here too, and on
    22 December it let one ask in thirty through with part of the (104)
    schedule gone: drop two seniority bands of seven and nothing noticed.
    The band that goes missing is somebody's.

    "Any row" means any row is_owed() says this question wants, and only
    those are printed.
    """
    today = today or datetime.now(PLANT_TZ).date()
    present = set()
    for table in markdown_tables(answer):
        present.update(table_rows(table))

    required = set(required)
    additions = []
    for chunk in chunks:
        number = SECTION_KEY.search(chunk.get("citation") or "")
        if not number:
            continue
        must = (chunk.get("source"), number.group(1)) in required
        if not must and not cites(answer, number.group(1)):
            continue
        for table in markdown_tables(chunk.get("text") or ""):
            rows = table_rows(table)
            if must:
                # Header and rule, then the lines whose rows are owed.
                data = [ln for ln in table if not TABLE_RULE.match(ln)][1:]
                keep = [is_owed(row, question, today) for row in rows]
                table = ([ln for ln in table if ln not in data]
                         + [ln for ln, k in zip(data, keep) if k])
                rows = [row for row, k in zip(rows, keep) if k]
            if not rows:
                continue
            missing = [r for r in rows if r not in present]
            # Half, not all: the model often lifts a row or two into
            # prose, and that is not the table. A required section has
            # no such allowance.
            if not missing or (not must and len(missing) * 2 <= len(rows)):
                continue
            present.update(rows)
            additions.append("\n".join(table)
                             + f"\n\n({short_citation(chunk)})")

    if not additions:
        return answer

    log(f"Restored {len(additions)} table(s) the answer was given "
        f"and omitted")
    body, _, tail = answer.rstrip().rpartition("\n")
    if "Unofficial" not in tail:
        body, tail = answer.rstrip(), ""
    block = "\n\n".join(additions)
    return f"{body.rstrip()}\n\n{block}\n\n{tail}".rstrip()


# Questions about how much time off somebody has. The floor also fires on
# a plain "which days are paid holidays", where leaving vacation out is
# the right answer, so the second ask below must not.
TIME_OFF_RE = re.compile(r"\b(?:days?|time)\s+off\b|\bvacation\b", re.I)


def left_out(question, answer, chunks):
    """Required sections that were in hand and the answer never cites."""
    if not TIME_OFF_RE.search(question or ""):
        return []
    held = {(c.get("source"), m.group(1)) for c in chunks
            if (m := SECTION_KEY.search(c.get("citation") or ""))}
    return [key for key in floor_sections(question)
            if key in held and not cites(answer, key[1])]


SEE_ALSO = {"en": "See also", "es": "Vea tambi\u00e9n", "fr": "Voir aussi"}


def point_to(answer, missing, chunks, language="en"):
    """Cite what the model would not, after it has been asked twice.

    Two cases. The model printed a section's table and did not say whose it
    was, so the citation goes under that table. Or it said nothing of a
    section at all, and then the member is at least told it exists and
    where: one line, claiming nothing about what it says. An answer that
    leaves out how vacation is scheduled, without a word, reads as if there
    were no rule.
    """
    pointers = []
    for key in missing:
        mine = [c for c in chunks if c.get("source") == key[0]
                and (m := SECTION_KEY.search(c.get("citation") or ""))
                and m.group(1) == key[1]]
        rows = {row: c for c in mine
                for table in markdown_tables(c.get("text") or "")
                for row in table_rows(table)}
        lines, after, whose = answer.splitlines(), None, None
        for table in markdown_tables(answer):
            hit = next((rows[r] for r in table_rows(table) if r in rows), None)
            if hit:
                # The end of that table, where its citation belongs.
                size = len(table)
                after = next(i + size for i in range(len(lines))
                             if [x.rstrip() for x in lines[i:i + size]]
                             == table)
                whose = hit
        if whose:
            lines[after:after] = ["", f"({short_citation(whose)})", ""]
            answer = "\n".join(lines)
        elif mine:
            # Where the section starts, not whichever piece came first.
            pointers.append(short_citation(
                min(mine, key=lambda c: c.get("page") or 0)))
    if not pointers:
        return answer
    body, _, tail = answer.rstrip().rpartition("\n")
    if "Unofficial" not in tail:
        body, tail = answer.rstrip(), ""
    word = SEE_ALSO.get(language, SEE_ALSO["en"])
    line = f"{word}: {'; '.join(pointers)}"
    return f"{body.rstrip()}\n\n{line}\n\n{tail}".rstrip()


def ask_again(question, answer, chunks, messages, language="en"):
    """One more try, when the answer skipped a section it was given.

    A dropped table can be put back in code. (79) Vacation Time Off is
    prose, so it cannot, and the model left it out of one or two asks in
    thirty however the prompt was worded. Told exactly what is missing it
    has a much smaller job. Once only, only when something is missing,
    and the first answer stands unless the second is strictly better.

    Both answers arrive and are judged with their tables back in. Judging
    the second one raw threw away a retry that had added (79), because it
    said "the schedule" without citing (104) again -- a citation the
    restored table was about to supply.
    """
    missing = left_out(question, answer, chunks)
    if not missing:
        return answer
    names = "; ".join(section_titles(chunks, missing))
    log(f"Answer left out {names}; asking once more")
    try:
        second = openai.chat.completions.create(
            model=ANSWER_MODEL,
            messages=messages + [
                {"role": "assistant", "content": answer},
                {"role": "user", "content":
                 f"That answer leaves out {names}, which is in the "
                 f"excerpts. Write the whole answer again with it "
                 f"included and cited, keeping everything that was "
                 f"already right. Use only the excerpts. If it does not "
                 f"apply to this question, say so in one line with its "
                 f"citation."}],
        ).choices[0].message.content or ""
    except Exception as e:
        log(f"The second ask failed, keeping the first: "
            f"{type(e).__name__}: {e}")
        return point_to(answer, missing, chunks, language)
    second = restore_tables(number_names(second, chunks), chunks,
                            question=question,
                            required=floor_sections(question))
    still = left_out(question, second, chunks)
    if set(still) < set(missing):
        log("The second ask covered it" if not still else
            "The second ask covered some of it")
        return point_to(second, still, chunks, language)
    log("The second ask was no better, keeping the first. It cited: "
        + "; ".join(re.findall(r"\([^()\n]*(?:\(\w+\)[^()\n]*)*\)",
                              second)[:6])[:300])
    return point_to(answer, missing, chunks, language)


def generate_answer(question, chunks, language="en", books=None, history=None):
    messages = [{
        "role": "user",
        "content": PROMPT.format(**prompt_fields(
            today=datetime.now(PLANT_TZ).strftime("%A, %d %B %Y"),
            context=build_context(chunks,
                                  required=floor_sections(question)),
            question=question,
            language=language,
            books=", ".join(books) if books else "",
            history=history_lines(history))),
    }]
    response = openai.chat.completions.create(
        model=ANSWER_MODEL, messages=messages)
    answer = response.choices[0].message.content or ""
    # Tables first, then look for what is missing: a restored table brings
    # its citation with it, so only prose is ever asked for again.
    answer = restore_tables(number_names(answer, chunks), chunks,
                            question=question,
                            required=floor_sections(question))
    answer = ask_again(question, answer, chunks, messages, language)
    return with_disclaimer(tidy(answer, chunks))


def count(*what, **about):
    """Add to today's totals. Never the reason an answer does not arrive."""
    if request.headers.get("X-Not-Counted"):
        return
    try:
        usage.add(db, datetime.now(PLANT_TZ).date(), *what, **about)
    except Exception as e:
        log(f"Could not count that: {type(e).__name__}")


@app.route("/chat", methods=["POST"])
def chat():
    try:
        payload = request.get_json(silent=True) or {}
        raw = payload.get("query")
        # A non-string query would blow up on .strip() and surface as a 500.
        user_query = raw.strip() if isinstance(raw, str) else ""
        if not user_query:
            return jsonify({"error": "Query not provided"}), 400

        if len(user_query) > MAX_QUERY_CHARS:
            return jsonify({"error": (
                f"That question is too long. Keep it under "
                f"{MAX_QUERY_CHARS} characters.")}), 400

        if over_rate_limit(client_ip()):
            return jsonify({"error": (
                "Too many questions at once. Give it a minute and try "
                "again.")}), 429

        plant = (payload.get("plantLocation") or "").strip().lower()
        language = (payload.get("language") or "en").strip().lower()
        if language not in LANGUAGES:
            language = "en"
        history = clean_history(payload.get("history"))

        # First of all, and neither logged nor counted. The one thing the
        # books say on the subject is an exclusion from a benefit.
        help_now = contacts.crisis(
            user_query, language,
            contacts.load() if plant == contacts.PLANT else None)
        if help_now:
            return jsonify({"answer": help_now, "citations": [],
                            "kind": "help"})

        if plant == contacts.PLANT:
            people = contacts.answer(user_query, contacts.load())
            if people:
                count("contacts")
                return jsonify({"answer": people, "citations": [],
                                "kind": "plant_info"})

        # Before retrieval, not after. A food truck question must never
        # reach the books, pick up a citation on the way back, and arrive
        # looking like contract language. kind marks it so the browser can
        # render it as what it is.
        if FOOD_TRUCK_RE.search(user_query):
            count("updates")
            return jsonify({
                "answer": food_truck_answer(plant),
                "citations": [],
                "kind": "plant_info",
            })

        if PODCAST_RE.search(user_query) or PODCAST_LIST_RE.search(user_query):
            count("updates")
            return jsonify({
                "answer": podcast_answer(question=user_query),
                "citations": [],
                "kind": "plant_info",
            })

        search_for, reuse = condense(user_query, history)

        # Asked to reword the last answer, work from the excerpts that
        # produced it. The browser sends them back rather than the server
        # holding them: Cloud Run runs more than one instance and the next
        # question is not guaranteed to land on the one that answered the
        # last, so a server-side cache would miss at random.
        carried = clean_context(payload.get("context")) if reuse else []
        if carried:
            chunks = carried
            log(f"Reusing {len(chunks)} excerpts from the previous answer")
        else:
            chunks = follow_references(retrieve(search_for, plant=plant))
        books = available_books(plant)
        log(f"Query: {user_query[:80]} [{plant or 'no plant'}]"
            f"{f' via {search_for[:60]!r}' if search_for != user_query else ''}"
            f" -> {len(chunks)} chunks")

        if not chunks:
            count("questions", "unsourced", plant=plant, language=language)
            have = ", ".join(books) if books else "no books"
            return jsonify({
                "answer": "I couldn't find anything in the contract for that. "
                          f"What I have loaded is: {have}. If what you're "
                          "asking about lives in a different book, it isn't "
                          "here yet — ask your committeeperson rather than "
                          "taking this as a no.\n\n"
                          + DISCLAIMER,
                "citations": [],
                "books": books,
            })

        answer = generate_answer(user_query, chunks, language, books, history)
        try:
            used = cited_chunks(answer, chunks)
        except Exception as e:
            # The answer is worth more than a tidy list under it.
            log(f"Could not match citations: {type(e).__name__}: {e}")
            used = set(range(len(chunks)))
        try:
            notes = footnotes(answer, chunks)
            used |= {i for n in notes for x in n["notes"] for i in x["of"]}
        except Exception as e:
            log(f"Could not shorten citations: {type(e).__name__}: {e}")
            notes = []
        log(f"Cited {len(used)} of {len(chunks)} excerpts")
        # Excerpts the browser handed back are the browser's word for what
        # was cited, so they are not counted as sections.
        count("questions", *([] if used else ["unsourced"]),
              plant=plant, language=language,
              sections=[] if carried else [
                  f"{section_label(chunks[i])}, "
                  f"{BOOK_SUFFIX.sub('', chunks[i].get('source') or '')}"
                  for i in used if section_label(chunks[i])])
        return jsonify({
            "answer": answer,
            "footnotes": notes,
            # The excerpt rides along with the citation so a member can read
            # the clause instead of taking the summary on trust. A citation
            # asks to be believed; the paragraph underneath can be checked,
            # and checking is the whole point of naming the section.
            #
            # All of them go, because the browser hands them back when the
            # next question is about this answer. `cited` is which to show.
            "citations": [
                {
                    "id": c.get("id"),
                    "citation": c.get("citation"),
                    "label": section_label(c),
                    "page": c.get("page"),
                    "source": c.get("source"),
                    "text": (c.get("text") or "")[:MAX_EXCERPT_CHARS],
                    "cut": len(c.get("text") or "") > MAX_EXCERPT_CHARS,
                    "cited": i in used,
                }
                for i, c in enumerate(chunks)
            ],
            "books": books,
        })

    except UNREACHABLE as e:
        # The contract could not be read. Say that, rather than
        # "something went wrong handling that question", which tells a
        # member their question was the problem and leaves them
        # rewording a question that was fine.
        log(f"Firestore unreachable in /chat: {type(e).__name__}: {e}")
        count("questions", "failed")
        return jsonify({"error": "I can't reach the contract right now. "
                                 "That's a problem on my end, not your "
                                 "question — try again in a minute."}), 503

    except Exception as e:
        log(f"Error in /chat: {e}\n{traceback.format_exc()}")
        count("questions", "failed")
        return jsonify({"error": "Something went wrong handling that question."}), 500


_time_off_cache = {"at": None, "sections": None}


def time_off_sections():
    """Every chunk of the three time-off sections, in reading order.

    Kept as long as the index is, since only a reload changes them. Never
    kept in part: a chunk that failed to load is an error, not a shorter
    list of holidays.
    """
    index = read_index()
    if (_time_off_cache["sections"]
            and _time_off_cache["at"] == index["at"]):
        return _time_off_cache["sections"]
    out = {}
    for number in time_off.SECTIONS:
        ids = index["sections"].get((time_off.BOOK, number))
        if not ids:
            raise LookupError(f"no section ({number}) in the index")
        out[number] = [load_chunk(i) for i in ids]
        if None in out[number]:
            raise LookupError(f"a chunk of ({number}) is gone")
    _time_off_cache.update(at=index["at"], sections=out)
    return out


@app.route("/time-off", methods=["GET"])
def time_off_page():
    """Holidays and vacation hours off the contract's own tables. No model."""
    if over_rate_limit(client_ip()):
        return jsonify({"error": "Too many at once. Give it a minute and "
                                 "try again."}), 429
    try:
        page = time_off.build(time_off_sections(),
                              datetime.now(PLANT_TZ).date(), log)
    except Exception as e:
        log(f"Error in /time-off: {type(e).__name__}: {e}")
        return jsonify({"error": "We can't reach the contract right now. "
                                 "Try again in a minute."}), 503
    count("time_off")
    res = jsonify(page)
    # "Still to come" is worked out from today, so yesterday's copy is wrong.
    res.headers["Cache-Control"] = "no-store"
    return res


@app.route("/contacts", methods=["GET"])
def contacts_page():
    """The Local's reps, sorted for a member. 404 until they may be shown."""
    if over_rate_limit(client_ip()):
        return jsonify({"error": "Too many at once. Give it a minute and "
                                 "try again."}), 429
    roster = contacts.load()
    if not roster:
        return jsonify({"error": "Not available yet."}), 404
    count("contacts")
    ours = (request.args.get("plant") or "") == contacts.PLANT
    return jsonify(contacts.page(roster) if ours else {})


@app.route("/stub-check", methods=["POST"])
def check_stub():
    """One member's pay stub against the rate card.

    Nothing about it is kept: not stored, and not logged either, including
    when it fails. An error message can quote the value that caused it, so
    only the kind of error is written down.
    """
    try:
        if over_rate_limit(client_ip()):
            return jsonify({"error": "Too many at once. Give it a minute "
                                     "and try again."}), 429
        stub, blanks, errors = stub_check.from_form(
            request.get_json(silent=True))
        if errors:
            return jsonify({"errors": errors}), 400
        report = stub_check.audit(stub, stub_check.load_card())
        count("stubs")
        return jsonify(stub_check.as_dict(report, blanks))
    except stub_check.CardNotReviewed:
        return jsonify({"error": "The pay stub checker is closed while its "
                                 "rules are checked against the book."}), 503
    except Exception as e:
        log(f"Error in /stub-check: {type(e).__name__}")
        return jsonify({"error": "Something went wrong checking that."}), 500


@app.route("/feedback", methods=["POST"])
def feedback():
    """A member telling us an answer was wrong is the most useful signal
    this site produces, so it is written down rather than logged and lost.

    The question and the answer are stored with the rating, because a bare
    thumbs-down names nothing you could go and fix. That means storing a
    sentence a member typed, so it is kept only when they choose to send
    it, it is capped, and it expires. No IP, no identity.
    """
    try:
        payload = request.get_json(silent=True) or {}

        rating = payload.get("rating")
        if rating not in ("up", "down"):
            return jsonify({"error": "Rating not provided"}), 400

        if over_rate_limit(client_ip()):
            return jsonify({"error": "Too many at once. Try again shortly."}), 429

        def text(key, cap):
            raw = payload.get(key)
            return (raw.strip()[:cap] if isinstance(raw, str) else "")

        language = (payload.get("language") or "en").strip().lower()
        if language not in LANGUAGES:
            language = "en"

        db.collection(FEEDBACK_COLLECTION).add({
            "rating": rating,
            "comment": text("comment", 2000),
            "question": text("question", MAX_QUERY_CHARS),
            "answer": text("answer", 8000),
            "plant": text("plant", 60).lower(),
            "language": language,
            "createdAt": datetime.now(tz=ZoneInfo("UTC")),
            "expiresAt": datetime.now(tz=ZoneInfo("UTC")) + timedelta(days=FEEDBACK_TTL_DAYS),
        })

        log(f"Feedback: {rating} on {text('question', 60)!r}")
        return jsonify({"ok": True})

    except Exception as e:
        log(f"Error in /feedback: {e}\n{traceback.format_exc()}")
        return jsonify({"error": "Could not record that."}), 500


@app.route("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.route("/food-trucks", methods=["GET"])
def food_trucks():
    """The schedule as text for one plant.

    Same words the chat answer gives, so a member who reads it in one place
    and asks about it in the other is told the same thing.
    """
    plant = (request.args.get("plant") or "").strip().lower()
    return jsonify({"answer": food_truck_answer(plant), "kind": "plant_info"})


@app.route("/podcast", methods=["GET"])
def podcast():
    """Reviewed episode summaries, newest first.

    Drafts are withheld: an unreviewed summary of real people talking
    about their own plant is not something to put in front of members.
    """
    eps = reviewed_episodes(limit=10)
    return jsonify({
        "episodes": [{
            "title": e.get("title"),
            "published": e.get("published"),
            "url": e.get("url"),
            "topics": e.get("topics") or [],
            # "key" rides along so the screen can lead with the points
            # that matter, the same way the chat answer does. Without it
            # the two surfaces would disagree about what an episode is
            # mostly about, which is worse than either choice alone.
            "bullets": [{"at": b.get("at"), "point": b.get("point"),
                         "key": b.get("key") is True}
                        for b in (e.get("bullets") or [])],
        } for e in eps],
        "kind": "plant_info",
    })


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "healthy", "service": "union-buddy"})


if __name__ == "__main__":
    app.run(debug=False, port=int(os.environ.get("PORT", 8080)), host="0.0.0.0")
