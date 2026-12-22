#!/usr/bin/env python3
"""Draft bullet points for a Local 1700 plant-update video, for review.

    pip install youtube-transcript-api --break-system-packages
    python3 draft_episode.py list
    python3 draft_episode.py draft cp4kGfNyujs

The Pi drafts new episodes by itself ('auto'). To review one, in Cloud Shell:

    python3 draft_episode.py fetch          bring drafts into podcast.json
    python3 draft_episode.py approve        list what is waiting
    python3 draft_episode.py approve <id>   what to check; publishes when clear

Nothing reaches members until 'approve' says so, and that is the point.

Why a human step, when the rest of this app runs unattended: the captions
are machine-made and they mangle exactly the words that matter. In the
first two minutes of the October 2026 episode they render the EAP reps as
"Misha Reed and Key Bell"; the Local's own posting spells them Mecia Reed
and Charles Bell. Those are the two people a member in trouble is being
told to call. A summary that misnames them, or that has the president
saying something near to but not what he said, is Union Buddy's mistake
landing on the Local's name -- and unlike a wrong contract answer, there
is no section a member can turn to and check.

So: every bullet carries a timestamp, the draft is yours to correct, and
what members read says plainly that it is a summary of what was said and
not the Local speaking.
"""

import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

CHANNEL_ID = os.environ.get("PODCAST_CHANNEL_ID", "UCoThotQSRp2nwCThT8vYxig")
FEED = f"https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}"
OUT = Path(os.environ.get("PODCAST_FILE", "podcast.json"))
# Kept in step with main.py's ANSWER_MODEL deliberately, and there is a
# test that fails if they drift apart.
#
# gpt-5-mini was deprecated on 11 December 2026. main.py was fixed that
# day and this file was not, because nothing here runs on a schedule and
# nothing here is covered by the eval -- so the breakage waited eight
# days for someone to draft an episode, and surfaced as a 404 traceback
# at midnight with two new episodes to get out.
#
# If a summary ever genuinely wants a different model from the answers,
# change it and change the test with it. The test exists so that is a
# decision rather than an oversight.
MODEL = os.environ.get("SUMMARY_MODEL", "gpt-5.4-mini")

# What the summary may and may not do. The rules are narrow on purpose:
# the input is machine-made text of real, named people talking about their
# own plant, and the cost of a confident mistake lands on them.
#
# One pass over fifty minutes, asked for a dozen points, has to choose
# hard -- and the choosing was not stable. Two runs over the October 2026
# episode disagreed about whether to keep "the company is not talking
# about laying off anybody", which is the sentence members care most
# about. So the transcript is cut into windows and each is asked for what
# it holds. Nothing has to beat the rest of the episode to survive.
PROMPT = """You are drafting bullet points for members of UAW Local 1700 \
about a plant update video, from an automatic transcript.

You are given ONE WINDOW of the video, not the whole thing. Report what \
is in this window. Do not summarise the episode.

The transcript is machine-made. It misspells names, plant terms and \
acronyms. Treat every proper noun in it as uncertain.

Rules:
- Only report what a speaker actually said. Never infer, complete or \
tidy up a half-finished thought.
- Write the bullet in plain shop-floor English, short sentences. Each \
one must read on its own: say who or what it is about rather than \
opening with "said" or "told members".
- Give the timestamp where each point starts, as mm:ss.
- Never write a bullet that is only a list of who is present or who is \
missing. A member does not need the roll call. Name a person when what \
they said or did is the point, and not otherwise.
- Where a point depends on a name, a date or a section of the contract, \
put [CHECK] immediately after it.
- Do NOT put [CHECK] on a phone number. Numbers are checked against the \
roster afterwards, by digits.
- If the transcript is too garbled to be sure what was said, leave it \
out rather than guessing.
- Do not write a conclusion, an opinion, or anything about what members \
should do.
- NEVER quote. No quotation marks, no reproducing a speaker's words. \
Quotation marks claim exact words and this transcript is a machine's \
guess at them, so a quote attributed to a named person is a sentence \
they may never have said. Say what was said, in your own plain words.
- A point earns its place only if a member would know something they \
need or do something differently. Leave out greetings, sign-offs, \
banter, a speaker's own health or weekend, and anything that is only \
somebody talking. Fewer bullets is the right answer for a quiet window; \
none at all is fine.
- If the captions stumble over a number -- repeating it, correcting \
themselves, giving two in a row -- leave the number out and say the \
point without it. "6,500 6,800 people, 1,400, it was the 1400, 144 \
voted" is the transcript failing, not a figure.

NAMES AND TERMS. You are given the Local's people and the plant's own \
vocabulary. For each:
- If the garbled form is listed among that entry's known mis-spellings, \
write the proper form and do NOT mark it [CHECK].
- If it is not listed but you judge it to be that person or term anyway, \
write the proper form AND mark it [CHECK]. That is a guess, however \
good, and the reviewer must be the one to accept it.
- If you cannot place it, write it as heard and mark it [CHECK].
Report every substitution you made in "resolved", including the ones \
you were confident about.

Mark a bullet "key": true when a member who read only a handful of \
points from this episode would need that one -- work being lost or \
added, pay, a deadline, a vote, a closure or layoff, somewhere they \
have to be. Housekeeping, thanks, reminders of standing arrangements \
and anything a member could miss without cost are not key. Most \
windows hold no key point at all. Never mark more than one.

Return JSON only:
{"bullets": [{"at": "mm:ss", "point": "...", "key": true|false}],
 "topics": ["short topic", ...],
 "resolved": [{"heard": "...", "wrote": "...", "listed": true|false}]}

HOW MANY. An empty list is a good answer and the commonest right one. \
Most windows of a meeting hold one thing a member needs; a great many \
hold nothing at all. Report what is there and stop. If you find \
yourself looking for another point to add, there isn't one, and what \
you are about to write is talk rather than news. Three from a single \
window is already a lot and means the window held three separate \
things a member must act on. At most 2 topics. "listed" is true only \
when the garbled form appeared in that entry's known mis-spellings."""


# The window prompt has asked for restraint since it was written -- in
# two places, in plain words. Across the three episodes on file it was
# obeyed exactly zero times: 45 windows, 45 sets of exactly three
# bullets, which is the old closing line's "at most 3" read as a quota.
# A ceiling is a target, as the comment above the sign-off fold already
# warned.
#
# So the wording above is the request and this is the guarantee. One
# pass over every candidate the windows produced, which is the first
# time anything in this script sees the whole episode: the windows each
# see a slit and cannot tell that four of them reported the same
# announcement, or that theirs was the only point in fifty minutes that
# mattered.
DISTIL_PROMPT = """You are editing a draft summary of a UAW Local 1700 \
plant update video, for members.

You get every point five separate readings of the video produced. Each \
reading saw ten minutes and nothing else, so the draft repeats itself, \
carries padding, and has no sense of what mattered most. You can see \
all of it at once. Cut it to what a member needs.

- Keep a point only if a member would know something they need or do \
something differently for having read it. Most drafts of this kind are \
about half padding.
- Where two or more points are the same announcement seen from \
different windows, keep ONE. Keep the earliest timestamp of them.
- Keep the wording you are given. You may shorten a point or merge two \
into one sentence. You may NOT add a fact, a number, a name, a date or \
a consequence that is not already in the text you were given. You \
cannot hear the recording; everything you know came from these lines.
- Keep every [CHECK] marker that is on a point you keep. It means a \
human has not yet verified that name or number, and removing it would \
publish a guess as a fact.
- Keep the "at" exactly as given. Never invent or adjust a timestamp.
- Order by timestamp, earliest first.
- Mark "key": true on the points a member who reads only a handful \
would need -- work lost or added, pay, a deadline, a vote, a closure or \
layoff, somewhere they have to be. Three at the very most, usually one \
or two, and none at all if the episode was quiet. These lead the \
summary and everything else sits behind a second tap.

Also name what the episode was about, as 3 to 6 short topics. These \
are how a member finds the episode later by subject, so use the words \
they would use -- "layoffs", "vacation", "skilled trades" -- not a \
heading you have invented for it. Each window named its own topics \
without seeing the others, so you will be given a long and repetitive \
list; merge it.

Return JSON only:
{"bullets": [{"at": "mm:ss", "point": "...", "key": true|false}],
 "topics": ["short topic", ...]}"""


ROSTER = Path(os.environ.get("ROSTER_FILE", "roster.json"))

# Ten digits in any arrangement. The captions grouped the attendance
# counselor's number as 586-9786106 -- right digits, wrong shape.
PHONE = re.compile(r"\(?\d{3}\)?[\s.-]?\d{3,4}[\s.-]?\d{3,4}")


def roster(key="people"):
    if not ROSTER.exists():
        return []
    try:
        return json.loads(ROSTER.read_text()).get(key, [])
    except ValueError as e:
        sys.exit(f"roster.json is not valid JSON: {e}")


def terms_block(terms):
    if not terms:
        return "(none on file)"
    out = []
    for t in terms:
        bits = [f"- {t['term']}"]
        if t.get("what"):
            bits.append(f"({t['what']})")
        if t.get("aliases"):
            bits.append("captions have written this as: "
                        + ", ".join(t["aliases"]))
        out.append(" ".join(bits))
    return "\n".join(out)


def roster_block(people):
    if not people:
        return "(no roster on file -- mark every name [CHECK])"
    out = []
    for p in people:
        bits = [p["name"]]
        if p.get("role"):
            bits.append(f"({p['role']})")
        if p.get("aliases"):
            bits.append("captions have written this as: "
                        + ", ".join(p["aliases"]))
        out.append("- " + " ".join(bits))
    return "\n".join(out)


def shared_first_names(people):
    """First names more than one person at this Local answers to.

    "Mike" is not a garbled name the roster can repair -- it is a
    correct one belonging to Michael Spencer, Mike Hudson and Michael
    Suchota. On 19 December one episode said "Mike" twice and meant
    the President the first time and the Division 6 committeeman the
    second; the draft guessed both, and happened to get both right.

    Aliasing the bare form to either of them would be worse than
    useless: every later "Mike" would come out as that person, with
    the [CHECK] removed, which is a wrong attribution printed as a
    fact. So the names are collected and the model is told to treat
    them as ambiguous by construction.
    """
    seen = {}
    for p in people:
        forms = [p.get("name", "")] + list(p.get("aliases") or [])
        for form in forms:
            first = str(form).strip().split(" ")[0]
            if len(first) < 2:
                continue
            seen.setdefault(first.lower(), set()).add(p.get("name"))
    out = {}
    for first, names in seen.items():
        if len(names) > 1:
            out[first] = sorted(n for n in names if n)
    return out


def ambiguous_block(people):
    shared = shared_first_names(people)
    if not shared:
        return ""
    lines = [f"- \"{first.title()}\" could be: " + ", ".join(names)
             for first, names in sorted(shared.items())]
    return ("\n\nFIRST NAMES THAT BELONG TO MORE THAN ONE PERSON HERE. "
            "If the\ntranscript gives only one of these and no surname, you "
            "do NOT know\nwhich person is meant. Say the first name as "
            "heard, mark it [CHECK],\nand list the candidates in "
            "\"resolved\". Use a full name only when the\nspeaker gave "
            "one, or when what is being discussed makes it certain --\n"
            "and mark it [CHECK] even then.\n"
            + "\n".join(lines))


def apply_roster(bullets, people):
    """Replace every known mis-spelling with the name it belongs to.

    This was the model's job and the model forgot. On 19 December a
    summary went live saying "Misha Reed" -- a UAW EAP representative,
    the person a member in crisis is told to call, under a name that
    does not exist. "Misha Reed" was already listed in the roster as a
    known mis-spelling of Mecia Reed, and the prompt says a listed form
    is corrected silently and left unmarked, so nothing put a [CHECK]
    on it either. The one safeguard that should have been certain was a
    request, and the review had no reason to look.

    A listed alias is an exact-match lookup over a table the Local
    maintains. There is no judgement in it, which makes asking a
    language model to do it strictly worse than doing it here: the
    model can decline, and did.

    Whole words only, and case-insensitive, so "Key Bell" becomes
    "Keely Bell" without touching "Keybell Road" if the plant ever has
    one. The replacement keeps the roster's capitalisation, because the
    roster is where the Local spells its own people's names.
    """
    fixed = []
    for person in people:
        proper = (person.get("name") or "").strip()
        if not proper:
            continue
        for alias in person.get("aliases") or []:
            alias = str(alias).strip()
            if not alias or alias.lower() == proper.lower():
                continue
            # The roster keeps two kinds of alias under one key and only
            # one of them may be substituted.
            #
            # "Misha Reed" is a mis-hearing of a name: swapping it in is
            # the whole point. "the local", "the hall" and "the union
            # hall" belong to the Local 1700 Hall entry and are there so
            # a mention of the hall can be given its switchboard number.
            # They are references, not mis-spellings, and substituting
            # them turns "the local has opened forms for contract
            # proposals" into "Local 1700 Hall has opened forms".
            #
            # A mis-heard proper noun is written as a proper noun, so an
            # alias with no capital in it is the other kind. Crude, and
            # it holds for every entry in the roster today; the clean
            # version is a separate "misspellings" key, which means
            # changing the roster and the prompt that reads it.
            if not any(c.isupper() for c in alias):
                continue
            pattern = re.compile(rf"\b{re.escape(alias)}\b", re.IGNORECASE)
            for b in bullets:
                point = b.get("point") or ""
                if pattern.search(point):
                    b["point"] = pattern.sub(proper, point)
                    fixed.append((alias, proper))
    return fixed


def check_phones(bullets, people):
    """A number reaches a member only if the roster has those digits.

    Everything else is cut. A wrong number for the attendance counselor
    costs a member points; there is no version of this worth guessing at.
    """
    known = {}
    for p in people:
        for num in p.get("phones") or ([p["phone"]] if p.get("phone") else []):
            known[re.sub(r"\D", "", num)] = num

    cut = []
    for b in bullets:
        text = b.get("point") or ""

        def fix(m):
            digits = re.sub(r"\D", "", m.group(0))
            if digits in known:
                return known[digits] + "\x00"   # mark it verified
            cut.append(m.group(0))
            return "[number not in roster -- CHECK]"

        text = PHONE.sub(fix, text)
        # A verified number needs no marker, whatever the model decided. A
        # review list is only read if everything in it means something.
        text = re.sub(r"\x00(\s*\[CHECK\])?", "", text)
        # ...and the cut marker says CHECK already, so a second one after
        # it is just more to read past.
        text = re.sub(r"(\[number not in roster -- CHECK\])\s*\[CHECK\]",
                      r"\1", text)
        b["point"] = text
    return cut


FEED_TRIES = int(os.environ.get("FEED_TRIES", "4"))


def feed_episodes(limit=15):
    """Titles, ids and dates from the channel's RSS. No API key needed.

    Retried, because YouTube's feed 503s. On 19 December it served
    `list` happily and then refused four drafting attempts in a row,
    twenty minutes apart, and the only output was a urllib traceback
    ten frames deep that says nothing about what to do next.

    Nothing here is YouTube's fault exactly -- a public feed owes
    nobody uptime -- but a transient 503 should cost a few seconds of
    waiting, not an evening.
    """
    ns = {"a": "http://www.w3.org/2005/Atom",
          "yt": "http://www.youtube.com/xml/schemas/2015"}
    last = None
    for attempt in range(FEED_TRIES):
        try:
            with urllib.request.urlopen(FEED, timeout=30) as r:
                root = ET.fromstring(r.read())
            break
        except (urllib.error.HTTPError, urllib.error.URLError,
                TimeoutError) as e:
            last = e
            reason = getattr(e, "code", None) or getattr(e, "reason", e)
            if attempt + 1 < FEED_TRIES:
                wait = 2 ** attempt
                print(f"  channel feed: {reason} -- retrying in {wait}s "
                      f"({attempt + 2} of {FEED_TRIES})", file=sys.stderr)
                time.sleep(wait)
    else:
        sys.exit(
            f"The channel feed is not answering ({last}).\n"
            "That is YouTube's end, not yours, and it is usually brief.\n"
            "\n"
            "Wait a few minutes and try again, or skip the feed entirely "
            "if you\nalready know the title and date from an earlier "
            "'list':\n"
            "\n"
            "  python3 draft_episode.py draft <id> \\\n"
            "      --title 'Plant Benefits' --published 2026-12-17")
    out = []
    for e in root.findall("a:entry", ns)[:limit]:
        out.append({
            "id": e.findtext("yt:videoId", "", ns),
            "title": (e.findtext("a:title", "", ns) or "").strip(),
            "published": (e.findtext("a:published", "", ns) or "")[:10],
        })
    return out


def transcript(video_id):
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        sys.exit("Install it first:\n"
                 "  pip install youtube-transcript-api --break-system-packages")
    api = YouTubeTranscriptApi()

    # A human-made caption track, when the channel has one, is worth
    # more than every other fix in this file put together: it is the
    # machine captions that turn Mecia Reed into "Misha Reed" and
    # Keely Bell into "Key Bell", and those are the two people a member
    # in trouble is told to call. Nothing downstream can repair a name
    # that was never in the text.
    #
    # Most channels have no manual track and this quietly falls back,
    # which is why the caller is told which it got: a reviewer checking
    # machine captions should be suspicious of every proper noun, and
    # one checking the uploader's own should not have to be.
    kind = "automatic"
    try:
        listing = api.list(video_id)
        try:
            track = listing.find_manually_created_transcript(["en"])
            kind = "human-made"
        except Exception:
            track = listing.find_generated_transcript(["en"])
        fetched = track.fetch()
    except Exception:
        # Older versions of the package, or a listing that will not
        # load. The plain fetch is what this did before and still works.
        fetched = api.fetch(video_id, languages=["en"])

    return [{"start": s.start, "text": s.text} for s in fetched], kind


TEMPERATURE = float(os.environ.get("SUMMARY_TEMPERATURE", "0"))

# Set once a model refuses the argument, so one window's rejection does
# not make every later window pay for the same round trip.
_no_temperature = False


def complete(messages):
    """One chat completion, pinned as far as the model allows.

    Temperature was never set here, so it ran at the default and the
    same episode summarised twice picked different points -- which is
    how a summary loses something that mattered last time. Zero is what
    this job wants: there is nothing creative about reporting what was
    said at a meeting.

    Some models accept only their default and reject the argument
    outright. Rather than guess which, try it and carry on without it,
    once, quietly. A drafting run must not die over a knob.
    """
    global _no_temperature
    # Imported here, as draft() does: the module is loaded by 'list' and
    # 'approve' too, and neither of those should need the package.
    import openai

    kwargs = {"model": MODEL, "messages": messages,
              "response_format": {"type": "json_object"}}
    if not _no_temperature:
        try:
            return openai.chat.completions.create(
                temperature=TEMPERATURE, **kwargs)
        except Exception as e:
            if "temperature" not in str(e).lower():
                raise
            _no_temperature = True
            print("  this model does not take a temperature; drafting "
                  "at its default, so two runs may differ",
                  file=sys.stderr)
    return openai.chat.completions.create(**kwargs)


def shape_of(episode):
    """What a reader would notice. Key order and absent keys are not it."""
    return (
        (episode.get("title") or "").strip(),
        tuple(((b.get("at") or "").strip(), (b.get("point") or "").strip())
              for b in episode.get("bullets") or []),
    )


def unpublished(local, published):
    """Approved episodes whose wording differs from what members read.

    The old hazard is gone. Episodes used to ride inside the image, so
    a deploy could take an approved one away -- it did, at 17:52 on
    19 December -- and ./deploy checked for exactly that. Once episodes
    moved to Firestore a deploy stopped being able to touch them, and
    that check became a false alarm waiting to happen, which is the
    thing that makes a guard worthless.

    This is the hazard that replaced it. podcast.json is the working
    copy and Firestore is the published one, so the two can now drift:
    fix a typo in the file, forget to publish, and git records a
    correction members never see. Quiet, and only findable by noticing.

    A warning rather than a refusal. Drift is untidy, not dangerous,
    and nothing about a deploy makes it worse.
    """
    live = {e.get("id"): e for e in published}
    out = []
    for e in local:
        if e.get("reviewed") is not True:
            continue
        there = live.get(e.get("id"))
        if there is None:
            out.append(f"{e.get('title', e.get('id'))} -- approved here, "
                       f"never published")
        elif shape_of(e) != shape_of(there):
            out.append(f"{e.get('title', e.get('id'))} -- edited since it "
                       f"was published")
    return out


def substitutions(entry):
    """The name decisions a reviewer actually has to make.

    The model reports every proper noun it considered, and mostly it
    left them alone: one draft listed thirteen, of which "Dan -> Dan",
    "Mr. Mims -> Mr. Mims" and "FMA -> FMA" were nine. A list that long
    gets skimmed, and the two real judgement calls are somewhere inside
    it.

    A trailing [CHECK] is not a change either. The marker is already on
    the bullet, which is where it does its work.
    """
    def bare(x):
        return re.sub(r"\s*\[CHECK\]\s*$", "", str(x or "")).strip()

    return [r for r in entry.get("resolved", [])
            if bare(r.get("heard")).lower() != bare(r.get("wrote")).lower()]


def distil(bullets, topics, title):
    """Cut the windows' candidates down to the episode's real points.

    Everything the model returns is checked back against what it was
    given, because this pass is the one place in the script that could
    quietly invent. It is handed text and asked to choose, and a model
    asked to choose will sometimes improve a sentence into something
    the recording does not support.

    Two guards, both cheap:

    A timestamp it did not receive means the point is not from this
    episode, so the point goes. That catches a fabricated bullet
    outright, because a made-up point cannot carry a real "at".

    A [CHECK] that went missing means an unverified name was rewritten
    into a plain claim -- the exact edit that turns "Key Bell [CHECK]"
    into "Keely Bell" with nothing left to tell the reviewer it was a
    guess. The original wording is put back for that point.
    """
    if len(bullets) < 2:
        return bullets, topics

    given = {}
    for b in bullets:
        given.setdefault((b.get("at") or "").strip(), b)

    lines = "\n".join(
        f'[{(b.get("at") or "").strip()}] {(b.get("point") or "").strip()}'
        for b in bullets)
    asked = (f"Video: {title}\n\n{lines}\n\n"
             f"Topics the windows named: {'; '.join(topics)}")
    try:
        rsp = complete([
            {"role": "system", "content": DISTIL_PROMPT},
            {"role": "user", "content": asked}])
        body = json.loads(rsp.choices[0].message.content)
        kept = body.get("bullets", [])
        merged = [t for t in body.get("topics", []) if str(t).strip()]
    except Exception as e:
        print(f"  could not edit the draft down ({type(e).__name__}); "
              f"keeping all {len(bullets)} points", file=sys.stderr)
        return bullets, topics

    out, seen = [], set()
    for b in kept:
        at = (b.get("at") or "").strip()
        source = given.get(at)
        if source is None:
            print(f"  dropped a point at {at or '??'} -- no window "
                  f"reported anything there", file=sys.stderr)
            continue
        if at in seen:
            continue
        seen.add(at)
        point = (b.get("point") or "").strip()
        if "CHECK" in (source.get("point") or "") and "CHECK" not in point:
            print(f"  {at}: the edit dropped a [CHECK]; keeping the "
                  f"original wording", file=sys.stderr)
            point = source.get("point")
        entry = {"at": at, "point": point or source.get("point")}
        if b.get("key") is True:
            entry["key"] = True
        out.append(entry)

    if not out:
        print("  the edit returned nothing usable; keeping all "
              f"{len(bullets)} points", file=sys.stderr)
        return bullets, topics

    out.sort(key=lambda b: _as_seconds(b.get("at")))
    print(f"  {len(bullets)} point(s) from the windows -> {len(out)} "
          f"after editing", file=sys.stderr)
    if len(merged) != len(topics):
        print(f"  {len(topics)} topic(s) -> {len(merged)}", file=sys.stderr)
    return out, (merged or topics)


def _as_seconds(at):
    parts = str(at or "").split(":")
    try:
        return sum(int(p) * 60 ** i for i, p in enumerate(reversed(parts)))
    except ValueError:
        return 0


def stamp(seconds):
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"


def as_text(segments):
    """Timestamped lines, so the model can cite where a point was made."""
    return "\n".join(f"[{stamp(s['start'])}] {s['text']}" for s in segments)


WINDOW = int(os.environ.get("WINDOW_SECONDS", "600"))   # ten minutes


def windows(segments, span=WINDOW):
    """Cut the transcript into spans, so no part has to win to survive."""
    if not segments:
        return []
    out, cur, edge = [], [], span
    for seg in segments:
        while seg["start"] >= edge:
            if cur:
                out.append(cur)
                cur = []
            edge += span
        cur.append(seg)
    if cur:
        out.append(cur)
    # A stub of a final window is the sign-off: "take it easy", "see you at
    # the family fun day". Asked for up to three points it produced three,
    # because a ceiling reads as a target. Fold it into the window before
    # it, where it is a few lines among many and gets passed over.
    if len(out) > 1:
        tail = out[-1]
        if tail[-1]["start"] - tail[0]["start"] < span / 2:
            out.pop()
            out[-1] = out[-1] + tail
    return out


def draft(video_id, title, published):
    # complete() does the importing now; this stays as the early check
    # so a missing key fails before the transcript is fetched rather
    # than after.
    if not os.environ.get("OPENAI_API_KEY"):
        sys.exit("OPENAI_API_KEY is not set in this shell.")
    people, terms = roster(), roster("terms")
    print(f"  roster: {len(people)} name(s), {len(terms)} term(s)",
          file=sys.stderr)
    segs, caption_kind = transcript(video_id)
    parts = windows(segs)
    print(f"  {len(segs)} {caption_kind} caption lines, "
          f"{stamp(segs[-1]['start'])} long, {len(parts)} window(s)",
          file=sys.stderr)

    bullets, topics, resolved = [], [], []
    for n, part in enumerate(parts, 1):
        lo, hi = stamp(part[0]["start"]), stamp(part[-1]["start"])
        print(f"  window {n}/{len(parts)}  {lo}-{hi}", end="\r",
              file=sys.stderr)
        rsp = complete(
            [{"role": "system", "content": PROMPT},
             {"role": "user", "content":
              f"People at this Local:\n{roster_block(people)}"
              f"{ambiguous_block(people)}\n\n"
              f"Plant terms:\n{terms_block(terms)}\n\n"
              f"Video: {title}\n"
              f"This window covers {lo} to {hi}.\n\n"
              f"{as_text(part)}"}])
        body = json.loads(rsp.choices[0].message.content)
        for b in body.get("bullets", []):
            # One window cannot see the episode, so it cannot know its
            # point is the most important thing in fifty minutes -- it
            # only knows the point matters. Keep the flag as a bool and
            # drop it when false, so podcast.json stays readable and a
            # human editing it sees "key": true only where something
            # claims to be key.
            if b.pop("key", False) is True:
                b["key"] = True
            bullets.append(b)
        topics += body.get("topics", [])
        resolved += body.get("resolved", [])
    print(file=sys.stderr)

    bullets.sort(key=lambda b: _as_seconds(b.get("at")))

    # The windows have each seen a slit. This is the first time anything
    # here sees the episode, so it is where repetition and padding can
    # actually be removed -- and where "which of these matters most" is
    # a question that can be asked at all.
    bullets, topics = distil(bullets, topics, title)

    # After the edit, so a name the editor reworded is still caught, and
    # before the phone check, so a corrected name sits beside a number
    # the roster has already agreed to.
    for alias, proper in apply_roster(bullets, people):
        print(f"  roster: {alias} -> {proper}", file=sys.stderr)

    # After the edit, not before: the editor may merge two points into
    # one sentence, and a number that survives a merge still has to be
    # one the roster knows.
    cut = check_phones(bullets, people)
    for num in cut:
        print(f"  cut a number not in the roster: {num}", file=sys.stderr)

    seen, uniq = set(), []
    for t in topics:
        if t.lower() not in seen:
            seen.add(t.lower())
            uniq.append(t)

    return {
        "id": video_id,
        "title": title,
        "published": published,
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "reviewed": False,
        "bullets": bullets,
        "topics": uniq,
        "resolved": resolved,
        # Recorded because it changes how hard a reviewer has to look.
        # Machine captions invent proper nouns; the uploader's own
        # usually do not.
        "captions": caption_kind,
    }


def load():
    if OUT.exists():
        return json.loads(OUT.read_text())
    return {"_comment": [
        "Summaries of the Local's plant update videos, for members.",
        "",
        "DRAFTS ARE NOT SHOWN TO MEMBERS. draft_episode.py writes an entry",
        "with reviewed: false. Read it against the recording, correct it,",
        "then run 'draft_episode.py approve <id>', which publishes it. Do",
        "not set reviewed by hand: that marks it without publishing it.",
        "",
        "The captions are machine-made and misname people. Anything marked",
        "[CHECK] is a name, number, date or contract section the summary",
        "depends on -- verify each one and take the marker out.",
        "",
        "This is NOT contract text and carries no citation. It is a summary",
        "of what was said, not the Local speaking.",
    ], "episodes": []}


def save(data):
    OUT.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def video_id_of(text):
    """The id in a bare id or any YouTube link.

    Two parsers used to disagree about this. The one guarding approved
    episodes read a share link, youtu.be/<id>?si=..., as whatever followed
    the "=", did not recognise the episode, and let a re-draft replace it.
    """
    text = (text or "").strip()
    m = re.search(r"(?:v=|youtu\.be/|/live/|/embed/|/shorts/)"
                  r"([A-Za-z0-9_-]{11})", text)
    return m.group(1) if m else text


def pending(data):
    """Episodes written but not yet released to members."""
    return [e for e in data.get("episodes", [])
            if e.get("reviewed") is not True]


def markers_left(entry):
    """Bullets still carrying a [CHECK], with their timestamps."""
    return [b for b in entry.get("bullets", [])
            if "CHECK" in (b.get("point") or "")]


def approve(video_id):
    """Flip reviewed to true -- the one step the tool can safely do.

    Added on 18 December. The drafting half of this was automated and
    the releasing half was "edit the JSON by hand", which is the step
    that actually went wrong: the markers came out, reviewed stayed
    false, and nothing reached members with no sign of why.

    The split is deliberate. Deleting a [CHECK] means "I listened to
    the recording and this is right", and no program can do that, so
    this refuses while any marker is left rather than stripping them.
    What it does is the fiddly bit -- find the entry, set one boolean,
    write valid JSON back -- which is mechanics, not judgement.
    """
    data = load()
    waiting = pending(data)
    if not video_id:
        if not waiting:
            print("Nothing is waiting for review.")
            return 0
        print("Drafts waiting for review:\n")
        for e in waiting:
            left = len(markers_left(e))
            print(f"  {e.get('id')}  {e.get('title', '(untitled)')}")
            print(f"    {len(e.get('bullets', []))} bullet(s), "
                  f"{left} still marked [CHECK]")
        print("\nApprove one with:  python3 draft_episode.py approve <id>")
        return 0

    video_id = video_id_of(video_id)
    for entry in data.get("episodes", []):
        if entry.get("id") == video_id:
            break
    else:
        print(f"No episode {video_id} in {OUT}.", file=sys.stderr)
        if waiting:
            print("Waiting: " + ", ".join(e.get("id", "?") for e in waiting),
                  file=sys.stderr)
        return 1

    if entry.get("reviewed") is True:
        # The file says so. Setting reviewed by hand makes it say so
        # without publishing anything, so this cannot promise more.
        print(f"{video_id} is already approved in {OUT}. If it is not on "
              f"the site:")
        print(f"  python3 draft_episode.py publish {video_id}")
        return 0

    left = markers_left(entry)
    if left:
        print(f"{len(left)} bullet(s) still marked [CHECK]:\n",
              file=sys.stderr)
        for b in left:
            print(f"  {b.get('at', '--:--')}  {b.get('point', '')}",
                  file=sys.stderr)
        print("\nA marker means the recording has not been checked against "
              "this.", file=sys.stderr)
        print("Listen, fix what is wrong, delete the marker, then approve.",
              file=sys.stderr)
        return 1

    # Deleting "[CHECK]" by hand leaves what it was sitting in: a space
    # before the full stop, or two spaces mid-sentence. The reviewer is
    # listening to a recording, not proofreading, and "a deep clean of
    # the bathrooms ." went out to members on 19 December. Tidied here
    # because this is the last place the text is touched before anyone
    # reads it.
    for b in entry.get("bullets", []):
        point = (b.get("point") or "")
        point = re.sub(r"[ \t]{2,}", " ", point)
        point = re.sub(r"\s+([.,;:!?])", r"\1", point)
        b["point"] = point.strip()

    print(f"{entry.get('title', '(untitled)')}  ({video_id})")
    keyed = [b for b in entry.get("bullets", []) if b.get("key") is True]
    if keyed:
        print(f"\nThe {len(keyed)} point(s) marked key lead the summary. "
              f"Everything else\nis behind \"ask for the rest\", so a "
              f"point that matters and is not\nmarked will be missed by "
              f"most members.\n")
    print("What members will read:\n")
    for b in entry.get("bullets", []):
        mark = "KEY " if b.get("key") is True else "    "
        print(f"  {mark}{b.get('at', '--:--')}  {b.get('point', '')}")

    entry["reviewed"] = True
    save(data)
    print(f"\nApproved. {OUT} updated.")
    title = entry.get("title") or video_id
    print()
    code = publish(video_id)
    if code != 0:
        print("\nApproved in the file but NOT published. Members still "
              "see\nthe previous version. Retry with:", file=sys.stderr)
        print(f"  python3 draft_episode.py publish {video_id}",
              file=sys.stderr)
        return code
    print("\nWorth committing so the wording has a history:")
    print(f"  git add podcast.json && git commit -m 'Podcast: {title}'")
    return 0


def episode_store():
    """The Firestore collection episodes are served from.

    Imported here rather than at module level: 'list' and 'approve'
    load this file too, and neither should need the Cloud libraries
    installed to run.
    """
    from google.cloud import firestore
    return firestore.Client().collection(
        os.environ.get("EPISODE_COLLECTION", "episodes"))


def publish(video_id=""):
    """Push reviewed episodes from podcast.json into Firestore.

    podcast.json stays the working copy and the history: it is what
    gets edited against the recording, and git is where the versions
    of a summary live. Firestore is the published copy -- what members
    actually read.

    The split keeps the review exactly as it was, in a file, in vim,
    and takes the deploy out of publishing. Until 19 December a
    corrected name reached members only after a container build, which
    is a strange price for a paragraph, and it meant a deploy could
    take an approved episode away, which one did.

    Only reviewed episodes go. A draft in the file is not a draft in
    Firestore; nothing unreviewed can be published by accident because
    nothing unreviewed is sent.
    """
    data = load()
    wanted = [e for e in data.get("episodes", [])
              if e.get("reviewed") is True
              and (not video_id or e.get("id") == video_id)]
    if not wanted:
        if video_id:
            print(f"{video_id} is not an approved episode in {OUT}.",
                  file=sys.stderr)
            return 1
        print(f"No approved episodes in {OUT}.", file=sys.stderr)
        return 1

    try:
        store = episode_store()
    except Exception as e:
        print(f"Could not reach Firestore: {type(e).__name__}: {e}",
              file=sys.stderr)
        print("Members keep seeing whatever is already published.",
              file=sys.stderr)
        return 1

    sent = 0
    for e in wanted:
        doc = dict(e)
        key = doc.pop("id", None)
        if not key:
            print(f"Skipping {e.get('title')!r}: no id to key it on.",
                  file=sys.stderr)
            continue
        try:
            store.document(key).set(doc)
        except Exception as err:
            print(f"Could not publish {e.get('title')!r}: "
                  f"{type(err).__name__}: {err}", file=sys.stderr)
            continue
        sent += 1
        print(f"  published  {e.get('published', '?')}  "
              f"{e.get('title', key)}")

    if not sent:
        return 1
    print(f"\n{sent} episode(s) live. No deploy needed -- the site reads "
          f"them\nwithin a minute.")
    return 0


AUTO_MAX = int(os.environ.get("AUTO_MAX_EPISODES", "2"))
AUTO_TRIES = int(os.environ.get("AUTO_MAX_TRIES", "6"))
FAIL_TRIES = int(os.environ.get("AUTO_FAIL_TRIES", "3"))


# Failures that say something about the EPISODE. Everything else -- the
# model down, YouTube blocking the address, a dropped connection -- says
# something about the night, and must not count against the episode: an
# eighteen-hour outage would otherwise be three strikes for everything the
# job touched, and set aside episodes there was nothing wrong with.
NO_TRANSCRIPT = {"TranscriptsDisabled", "NoTranscriptFound",
                 "VideoUnavailable", "VideoUnplayable", "AgeRestricted"}

# YouTube refusing this address. The next episode will be refused too, and
# asking again is how a short block becomes a long one.
BLOCKED = {"RequestBlocked", "IpBlocked"}

# YouTube writes automatic captions some time after the upload, and until
# then a new episode looks exactly like one with captions turned off.
CAPTION_GRACE_DAYS = int(os.environ.get("CAPTION_GRACE_DAYS", "7"))


def today():
    return datetime.date.today()


def earns_a_strike(error, published):
    """Is this a verdict on the episode, or just a bad night?"""
    if type(error).__name__ not in NO_TRANSCRIPT:
        return False
    try:
        age = (today() - datetime.date.fromisoformat(published[:10])).days
    except (TypeError, ValueError):
        return True
    return age >= CAPTION_GRACE_DAYS


def why(error):
    """One readable line. The transcript library opens with a blank one,
    so taking the first line logged "TranscriptsDisabled:" and no reason."""
    text = str(getattr(error, "cause", None) or error)
    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    return f"{type(error).__name__}: {first}"[:200]


def failure_store():
    """Where episodes that would not draft are remembered.

    A separate collection from episodes on purpose. 'episodes' is what
    the site reads and what fetch drains into podcast.json; a failure
    is neither a draft nor anything a member should ever see, so it
    has no business sitting in there with them.
    """
    from google.cloud import firestore
    return firestore.Client().collection(
        os.environ.get("FAILURE_COLLECTION", "episode_failures"))


def too_old(published, bodies):
    """Older than the oldest episode members can see?

    The back catalogue is not wanted. Working through it drafted ten
    episodes back to April -- picnics, a strike vote long settled -- and
    put them in front of the reviewer on every fetch. With nothing
    approved yet, or no date to go by, nothing is too old.
    """
    live = [b.get("published") for b in bodies
            if b.get("reviewed") is True and b.get("published")]
    return bool(live and published and published < min(live))


def auto(retry_parked=False):
    """Draft any episode the channel has and Firestore does not.

    The scheduled entrypoint. Nothing it writes is ever visible: every
    entry goes in with reviewed false, and the serving code only reads
    reviewed episodes. A machine summary of a union meeting, naming
    people members will ring, is not something to publish while nobody
    is looking.

    It only drafts ids Firestore has never seen. That one rule is what
    makes it safe to run unattended -- it can add, and it has no path
    by which it can replace. A reviewed episode cannot be clobbered by
    a job that never touches an id that already exists.

    AUTO_MAX because the channel has a dozen episodes nobody has ever
    summarised. Catching up two at a time means a backlog arrives at
    the speed a person can actually review it, rather than as twelve
    drafts and a bill. Oldest first, so the backlog comes in order.

    AUTO_MAX counts drafts that worked. It used to count attempts --
    the queue was sliced before anything was tried -- and on the first
    unattended run that was a permanent stall: the oldest episode had
    captions turned off, it spent the budget failing, and it would
    have done the same thing every six hours forever. AUTO_TRIES is
    the separate ceiling on attempts, so a wake where the model is
    down cannot burn through the whole backlog paying for failures.

    FAIL_TRIES sets aside an episode with no transcript to be had after
    that many tries. An outage does not count: see earns_a_strike.
    Some of them never will draft -- an episode with no captions is
    not a transient fault -- and retrying them forever means the log
    is noise and a real new failure is invisible in it.
    """
    try:
        store = episode_store()
    except Exception as e:
        print(f"Could not reach Firestore: {type(e).__name__}: {e}",
              file=sys.stderr)
        return 1

    known = {doc.id: (doc.to_dict() or {}) for doc in store.stream()}

    # Remembering failures is a convenience, not a safety rule, so it
    # is allowed to be unavailable. Without it the job still drafts --
    # it just retries the hopeless episodes, which is what it did
    # before any of this existed.
    fails = None
    failures = {}
    try:
        fails = failure_store()
        failures = {doc.id: (doc.to_dict() or {}) for doc in fails.stream()}
    except Exception as e:
        print(f"(no failure history: {type(e).__name__}: {e})",
              file=sys.stderr)

    feed = feed_episodes(50)
    fresh = [e for e in feed if e["id"] not in known
             and not too_old(e.get("published"), known.values())]
    fresh.sort(key=lambda e: e.get("published") or "")

    if not fresh:
        print("Nothing new on the channel.")
        return 0

    parked = {} if retry_parked else {
        vid: f for vid, f in failures.items()
        if f.get("tries", 0) >= FAIL_TRIES}
    queue = [e for e in fresh if e["id"] not in parked]
    held = [e for e in fresh if e["id"] in parked]

    if held:
        print(f"{len(held)} episode(s) set aside after {FAIL_TRIES} "
              f"failed attempts:")
        for e in held:
            print(f"    {e['published']}  {e['title']}: "
                  f"{parked[e['id']].get('reason', 'reason not recorded')}")
        print("  Try them again with:  "
              "python3 draft_episode.py auto --retry-parked")

    if not queue:
        print("\nNothing waiting that has not been set aside.")
        return 0

    print(f"{len(queue)} episode(s) with no summary; "
          f"drafting up to {min(len(queue), AUTO_MAX)}.")
    done = 0
    tried = 0
    for meta in queue:
        if done >= AUTO_MAX or tried >= AUTO_TRIES:
            break
        tried += 1
        print(f"\n--- {meta['published']}  {meta['title']}")
        try:
            entry = draft(meta["id"], meta["title"], meta["published"])
        except Exception as e:
            # One bad episode must not stop the rest, and must not
            # spend the budget either. A transcript can be missing, a
            # video can be a livestream with no captions.
            reason = why(e)
            print(f"  could not draft: {reason}", file=sys.stderr)
            if type(e).__name__ in BLOCKED:
                print("  YouTube is refusing this address; stopping until "
                      "the next wake.", file=sys.stderr)
                break
            if fails is not None and earns_a_strike(e, meta["published"]):
                seen = failures.get(meta["id"], {}).get("tries", 0) + 1
                try:
                    fails.document(meta["id"]).set({
                        "tries": seen,
                        "reason": reason,
                        "title": meta["title"],
                        "published": meta["published"],
                        "last": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                              time.gmtime()),
                    })
                except Exception:
                    pass
            continue
        entry["reviewed"] = False
        body = {k: v for k, v in entry.items() if k != "id"}
        store.document(meta["id"]).set(body)
        done += 1
        if fails is not None and meta["id"] in failures:
            # It drafted, so whatever was wrong with it is over.
            try:
                fails.document(meta["id"]).delete()
            except Exception:
                pass
        marked = len(markers_left(entry))
        print(f"  drafted: {len(entry.get('bullets', []))} point(s), "
              f"{marked} needing a check")

    left = len(queue) - done
    print(f"\n{done} drafted, not visible to anyone. "
          f"{left} still waiting." if left else
          f"\n{done} drafted, not visible to anyone.")
    print("Review them in Cloud Shell (not on the Pi):  "
          "python3 draft_episode.py fetch")
    return 0 if done or not tried else 1


def fetch(everything=False):
    """Bring unreviewed drafts down into podcast.json to be read.

    The job writes drafts straight to Firestore, which is the right
    place for them and a bad place to read them. Review happens in a
    file, in an editor, against a recording -- that has not changed
    and should not, because it is the part a person does.
    """
    try:
        store = episode_store()
    except Exception as e:
        print(f"Could not reach Firestore: {type(e).__name__}: {e}",
              file=sys.stderr)
        return 1

    data = load()
    episodes = data.setdefault("episodes", [])
    have = {e.get("id") for e in episodes}
    added = []
    stored = {doc.id: (doc.to_dict() or {}) for doc in store.stream()}
    for vid, body in stored.items():
        if body.get("reviewed") is True or vid in have:
            continue
        if not everything and too_old(body.get("published"),
                                      stored.values()):
            continue
        body["id"] = vid
        episodes.append(body)
        added.append(body)

    if not added:
        print("No drafts waiting.")
        return 0

    episodes.sort(key=lambda e: e.get("published") or "", reverse=True)
    save(data)
    for e in added:
        marked = len(markers_left(e))
        print(f"  {e.get('published', '?')}  {e.get('title', e['id'])}  "
              f"({len(e.get('bullets', []))} points, {marked} to check)")
    print(f"\n{len(added)} draft(s) written into {OUT}.")
    print("Read them against the recording, clear the markers, then:")
    print("  python3 draft_episode.py approve")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="recent episodes from the channel feed")
    d = sub.add_parser("draft", help="draft bullets for one episode")
    d.add_argument("video", help="video id, or a youtube URL")
    d.add_argument("--title", default="",
                   help="skip the channel feed and use this title")
    d.add_argument("--published", default="",
                   help="skip the channel feed and use this date "
                        "(YYYY-MM-DD); needs --title too")
    d.add_argument("--force", action="store_true",
                   help="re-draft an episode that is already approved, "
                        "throwing away the review")
    au = sub.add_parser(
        "auto", help="draft anything the channel has and we do not")
    au.add_argument("--retry-parked", action="store_true",
                    help="also try episodes that were set aside after "
                         "repeated failures")
    f = sub.add_parser("fetch",
                       help="bring unreviewed drafts into podcast.json")
    f.add_argument("--all", action="store_true",
                   help="include drafts older than anything approved")
    pub = sub.add_parser("publish",
                         help="push approved episodes to Firestore")
    pub.add_argument("video", nargs="?", default="",
                     help="video id; omit for every approved episode")
    a = sub.add_parser("approve",
                       help="release a checked draft to members")
    a.add_argument("video", nargs="?", default="",
                   help="video id or URL; omit to list what is waiting")
    args = ap.parse_args(argv)

    if args.cmd == "list":
        have = {e["id"] for e in load().get("episodes", [])}
        for e in feed_episodes():
            mark = "have" if e["id"] in have else "    "
            print(f"  {mark}  {e['published']}  {e['id']}  {e['title']}")
        return 0

    if args.cmd == "auto":
        return auto(args.retry_parked)

    if args.cmd == "fetch":
        return fetch(args.all)

    if args.cmd == "publish":
        return publish(args.video)

    if args.cmd == "approve":
        return approve(args.video)

    # Re-drafting replaces the entry outright, review and all. An hour
    # of listening against a recording, corrections typed in by hand
    # and every [CHECK] cleared, gone to a command that looks like it
    # only fetches something. It is the obvious way to lose that work,
    # and the obvious thing to do about it is ask first.
    vid = video_id_of(args.video)
    for e in load().get("episodes", []):
        if e.get("id") == vid and e.get("reviewed") is True \
                and not args.force:
            sys.exit(
                f"{vid} is already approved:\n"
                f"  {e.get('title', '(untitled)')} "
                f"({len(e.get('bullets', []))} points)\n"
                f"\nRe-drafting replaces it here with a fresh unreviewed "
                f"draft, so the corrections\nand the cleared [CHECK] "
                f"markers go with it. Members keep the version\nalready "
                f"published until you approve the new one.\n"
                f"\nIf that is what you want:\n"
                f"  python3 draft_episode.py draft {vid} --force")

    # The feed is only ever asked for a title and a date. When both are
    # given there is nothing to ask it for, which is the way through a
    # 503 that will not clear: 'list' has already printed them.
    if args.title and args.published:
        meta = {"id": vid, "title": args.title,
                "published": args.published}
        print("Using the title and date given; skipping the feed.",
              file=sys.stderr)
    else:
        meta = next((e for e in feed_episodes(50) if e["id"] == vid), None)
        if not meta:
            sys.exit(f"{vid} is not in the channel feed. Check the id.")

    print(f"Drafting {meta['title']!r}...", file=sys.stderr)
    entry = draft(vid, meta["title"], meta["published"])

    data = load()
    data["episodes"] = [e for e in data.get("episodes", []) if e["id"] != vid]
    data["episodes"].insert(0, entry)
    data["episodes"].sort(key=lambda e: e["published"], reverse=True)
    save(data)

    print(f"\n{entry['title']}  ({entry['published']})")
    print(f"topics: {', '.join(entry['topics'])}\n")
    keyed = [b for b in entry["bullets"] if b.get("key") is True]
    for b in entry["bullets"]:
        # KEY here, not only at approve time. These are the points that
        # lead the summary on both surfaces -- everything else sits
        # behind a second tap -- so which three they are is a judgement
        # to check now, while the recording is still open, rather than
        # to discover later.
        mark = "KEY" if b.get("key") is True else "   "
        print(f"  {mark} {b.get('at', '?'):>6}  {b.get('point', '')}")
    if keyed:
        print(f"\n  {len(keyed)} point(s) marked KEY lead the summary; "
              f"the other {len(entry['bullets']) - len(keyed)} sit behind "
              f"\"show all\".")
    else:
        print(f"\n  Nothing marked KEY, so the first "
              f"{min(5, len(entry['bullets']))} points lead by time order.")
    # "Mr. Mims -> Mr. Mims", "Dan -> Dan", "FMA -> FMA", "international
    # -> International". The model reports every proper noun it
    # considered, and most of those it left alone. Thirteen entries of
    # which nine changed nothing is a list a reviewer skims instead of
    # reads, and the two that matter are in there somewhere.
    #
    # A trailing [CHECK] is not a change either: the marker is already
    # on the bullet, which is where it does its work.
    real = substitutions(entry)
    guesses = [r for r in real if not r.get("listed")]
    listed = [r for r in real if r.get("listed")]
    if listed:
        print("  names the roster knew:")
        for r in listed:
            print(f"    {r.get('heard','?')}  ->  {r.get('wrote','?')}")
    if guesses:
        print("\n  NAMES IT GUESSED AT -- not in the roster's known "
              "mis-spellings:")
        for r in guesses:
            print(f"    {r.get('heard','?')}  ->  {r.get('wrote','?')}")
        print("  Each is a judgement call, not a lookup. Accept it by")
        print("  adding the heard form to that person's aliases, or fix it.")
    print()

    checks = len(markers_left(entry))
    print(f"\nDRAFT written to {OUT}. {checks} of {len(entry['bullets'])} "
          f"point(s) need checking.")
    print("Read it against the recording, fix what is wrong, remove the")
    print("markers, then:")
    print(f"  python3 draft_episode.py approve {vid}")
    print()
    print("Check what is MISSING as well as what is wrong. Two runs over")
    print("the same episode do not pick the same points, so something that")
    print("mattered last time can quietly drop out -- and a summary that")
    print("keeps a warning but loses the reassurance beside it reads worse")
    print("than no summary.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
