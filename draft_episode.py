#!/usr/bin/env python3
"""Draft bullet points for a Local 1700 plant-update video, for review.

    pip install youtube-transcript-api --break-system-packages
    python3 draft_episode.py list
    python3 draft_episode.py draft cp4kGfNyujs

It writes a DRAFT into podcast.json and prints it. Read it, fix it, commit
it. Nothing reaches members until you do, and that is the point.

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
import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

CHANNEL_ID = os.environ.get("PODCAST_CHANNEL_ID", "UCoThotQSRp2nwCThT8vYxig")
FEED = f"https://www.youtube.com/feeds/videos.xml?channel_id={CHANNEL_ID}"
OUT = Path(os.environ.get("PODCAST_FILE", "podcast.json"))
MODEL = os.environ.get("SUMMARY_MODEL", "gpt-5-mini")

# What the summary may and may not do. The rules are narrow on purpose:
# the input is machine-made text of real, named people talking about their
# own plant, and the cost of a confident mistake lands on them.
PROMPT = """You are drafting bullet points for members of UAW Local 1700 \
about a plant update video, from an automatic transcript.

The transcript is machine-made. It misspells names, plant terms and \
acronyms. Treat every proper noun in it as uncertain.

Rules:
- Only report what a speaker actually said. Never infer, complete or \
tidy up a half-finished thought.
- Write the bullet in plain shop-floor English, short sentences.
- Give the timestamp where each point starts, as mm:ss.
- Where a point depends on a name, a date or a section of the contract, \
put [CHECK] immediately after it. Those are what the captions get wrong \
and what a reviewer must verify against the recording.
- Do NOT put [CHECK] on a phone number. Numbers are checked against the \
roster afterwards, by digits, and flagged there if they do not match. \
Marking one here only buries the flags that mean something.
- If the transcript is too garbled at some point to be sure what was \
said, leave it out rather than guessing.
- Do not write a conclusion, an opinion, or anything about what members \
should do.
- Never write a bullet that is only a list of who is present or who is \
missing. A member does not need the roll call. Name a person when what \
they said or did is the point, and not otherwise.
- You are also given the plant's own terms and acronyms. Treat them \
exactly as the roster of people: write the proper form when the garbled \
version is plainly one of them, and do not mark it [CHECK].
- You are given a roster of people at this Local. When a garbled name in \
the transcript is plainly one of them -- by sound, or by the role \
mentioned beside it -- write the roster spelling and do NOT mark it \
[CHECK]. When you are not sure, write it as heard and mark it [CHECK]. \
Never put a roster name on a point the roster person was not part of.
- Write phone numbers exactly as the captions give them. They are \
checked against the roster afterwards and cut if they do not match, so \
do not reformat or repair them.

Return JSON only:
{"bullets": [{"at": "mm:ss", "point": "..."}], "topics": ["short topic", ...]}

Aim for 6 to 12 bullets covering the whole video, and 3 to 6 topics."""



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


def feed_episodes(limit=15):
    """Titles, ids and dates from the channel's RSS. No API key needed."""
    ns = {"a": "http://www.w3.org/2005/Atom",
          "yt": "http://www.youtube.com/xml/schemas/2015"}
    with urllib.request.urlopen(FEED, timeout=30) as r:
        root = ET.fromstring(r.read())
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
    fetched = api.fetch(video_id, languages=["en"])
    return [{"start": s.start, "text": s.text} for s in fetched]


def stamp(seconds):
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"


def as_text(segments):
    """Timestamped lines, so the model can cite where a point was made."""
    return "\n".join(f"[{stamp(s['start'])}] {s['text']}" for s in segments)


def draft(video_id, title, published):
    import openai
    if not os.environ.get("OPENAI_API_KEY"):
        sys.exit("OPENAI_API_KEY is not set in this shell.")
    people, terms = roster(), roster("terms")
    print(f"  roster: {len(people)} name(s), {len(terms)} term(s)",
          file=sys.stderr)
    segs = transcript(video_id)
    print(f"  {len(segs)} caption lines, {stamp(segs[-1]['start'])} long",
          file=sys.stderr)

    rsp = openai.chat.completions.create(
        model=MODEL,
        messages=[{"role": "system", "content": PROMPT},
                  {"role": "user", "content":
                   f"People at this Local:\n{roster_block(people)}\n\n"
                   f"Plant terms:\n{terms_block(terms)}\n\n"
                   f"Video: {title}\n\n{as_text(segs)}"}],
        response_format={"type": "json_object"},
    )
    body = json.loads(rsp.choices[0].message.content)
    bullets = body.get("bullets", [])
    cut = check_phones(bullets, people)
    for n in cut:
        print(f"  cut a number not in the roster: {n}", file=sys.stderr)
    return {
        "id": video_id,
        "title": title,
        "published": published,
        "url": f"https://www.youtube.com/watch?v={video_id}",
        "reviewed": False,
        "bullets": bullets,
        "topics": body.get("topics", []),
    }


def load():
    if OUT.exists():
        return json.loads(OUT.read_text())
    return {"_comment": [
        "Summaries of the Local's plant update videos, for members.",
        "",
        "DRAFTS ARE NOT SHOWN TO MEMBERS. draft_episode.py writes an entry",
        "with reviewed: false; it is served only once you have read it",
        "against the recording, corrected it, and set reviewed: true.",
        "",
        "The captions are machine-made and misname people. Anything marked",
        "[CHECK] is a name, number, date or contract section the summary",
        "depends on -- verify each one and take the marker out.",
        "",
        "This is NOT contract text and carries no citation. It is a summary",
        "of what was said, not the Local speaking.",
    ], "episodes": []}


def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="recent episodes from the channel feed")
    d = sub.add_parser("draft", help="draft bullets for one episode")
    d.add_argument("video", help="video id, or a youtube URL")
    args = ap.parse_args()

    if args.cmd == "list":
        have = {e["id"] for e in load().get("episodes", [])}
        for e in feed_episodes():
            mark = "have" if e["id"] in have else "    "
            print(f"  {mark}  {e['published']}  {e['id']}  {e['title']}")
        return 0

    vid = args.video
    m = re.search(r"(?:v=|youtu\.be/|/live/)([A-Za-z0-9_-]{11})", vid)
    if m:
        vid = m.group(1)

    meta = next((e for e in feed_episodes(50) if e["id"] == vid), None)
    if not meta:
        sys.exit(f"{vid} is not in the channel feed. Check the id.")

    print(f"Drafting {meta['title']!r}...", file=sys.stderr)
    entry = draft(vid, meta["title"], meta["published"])

    data = load()
    data["episodes"] = [e for e in data.get("episodes", []) if e["id"] != vid]
    data["episodes"].insert(0, entry)
    data["episodes"].sort(key=lambda e: e["published"], reverse=True)
    OUT.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")

    print(f"\n{entry['title']}  ({entry['published']})")
    print(f"topics: {', '.join(entry['topics'])}\n")
    for b in entry["bullets"]:
        print(f"  {b.get('at', '?'):>6}  {b.get('point', '')}")
    checks = sum(1 for b in entry["bullets"] if "CHECK" in b.get("point", ""))
    print(f"\nDRAFT written to {OUT}. {checks} of {len(entry['bullets'])} "
          f"point(s) need checking.")
    print("Read it against the recording, fix what is wrong, remove the")
    print('markers, set "reviewed": true, then commit. Until then members')
    print("see nothing.")
    print()
    print("Check what is MISSING as well as what is wrong. Two runs over")
    print("the same episode do not pick the same points, so something that")
    print("mattered last time can quietly drop out -- and a summary that")
    print("keeps a warning but loses the reassurance beside it reads worse")
    print("than no summary.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
