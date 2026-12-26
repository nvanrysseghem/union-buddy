# Union Buddy

An unofficial contract assistant for UAW-Stellantis hourly members, at
[unionbuddy.app](https://unionbuddy.app). It answers from the actual books and
cites the section, has a member chat room, and carries reviewed summaries of
the Local 1700 podcast.

## Where things run

| What | Where |
| --- | --- |
| Website and `/chat` | Cloud Run, service `cloudrun`, region `us-central1` |
| Contract index, episodes, feedback, chat room | Firestore |
| Podcast drafter | The Pi, in Docker (YouTube blocks cloud addresses) |

Two windows, and they are easy to mix up: **Cloud Shell** (`...@cloudshell`) for
everything except the drafter's container, and the **Pi** (`homelab@homelab`)
for only that.

## Changing the site (Cloud Shell)

```
cd ~/union-buddy && git pull
./check              # finds the right section?   want 36/36
./check phrasing     # complete however it is asked?   want 29 or 30 of 30
./deploy             # runs the unit tests, then deploys
```

Other modes: `./check tests`, `./check context "question"`, `./check section 79`,
`./check probe`, `./check --answers`. Each kind keeps its last run, as in
`~/.check-phrasing.log`, and `~/.check.log` is the latest of any kind.

## Every week (Cloud Shell)

```
cd ~/union-buddy && ./weekly
```

Gets the latest code and podcast drafts, shows members' reports and the week's numbers, and
ends with what is left to do. It publishes and deploys nothing. In the first week of a month
the list includes the monthly checks: `./check`, `./check phrasing`, the Pi's log, and
whether the Local has updated its steward and rep pages.

## What members say about the answers (Cloud Shell)

```
./check feedback             # reports nobody has dealt with
./check feedback done k3fz   # dealt with, stop listing it
```

These come from "Was this right?" under an answer. No names, deleted after 180 days,
and never written to a log. A report that turns out to be a wrong answer belongs in
`eval_questions.json`, so it can't come back.

## How much it gets used (Cloud Shell)

```
./check usage                # the last 30 days; ./check usage 7 for a week
```

Daily totals from `usage.py`: questions, plants, languages, sections. No row for a
question or a person. Google Analytics (`counting.js`) is separate and only sees which
screens were opened. "Count my visits" on the Privacy page turns both off in that
browser, so turn it off on any phone or computer used for testing.

If any of this changes, or what is logged or kept does, change the Privacy page in
`index.html` too.

## Who do I call? (reps and phone numbers)

`roster.json` holds the people; `contacts.py` sorts them for the page and for the chat
("who's my committeeman in Trim?"). Nothing shows while the file says `"public": false`.
To turn it off, set that to `false` and put `hidden` on the `nav-contacts` entry in
`index.html`; a test fails if only one is done. After an election or a new appointment,
change the person and `as_of`. `reps_as_of` is the Appointed Reps page's own "last
updated" date. `call_off` is the number for calling off work.

Stewards are under `stewards` in the same file, from the Local's Chief Stewards page, with
that page's own "last updated" date as `as_of`. Give each a `shift` and `departments`, plus
`area` and `teams` where a department is split. With none listed, the page stops asking for
a shift.

`contacts.crisis()` answers somebody who may hurt themselves with 988 before anything else
runs. It works whatever `public` says, and such a message is never logged, counted, saved
in Recent or sent on.

## Database backups (Cloud Shell)

```
./check backups              # is a copy being made every night?
```

Google makes one copy a day and keeps each for 14 days. `backups.py` has the command that
turned them on. A restore never touches the live database: it makes a second one beside it.

```
gcloud firestore backups list
gcloud firestore databases restore --source-backup=<name from the list> \
  --destination-database=restored
```

A copy does not carry the policies that delete old posts and reports, and a restored
database has its own security rules. Set both before anything points at it, and delete it
when done.

## Podcast episodes (Cloud Shell)

The Pi drafts new episodes every six hours and never publishes one.

```
python3 draft_episode.py fetch          # bring new drafts into podcast.json
python3 draft_episode.py approve        # list what is waiting
python3 draft_episode.py approve <id>   # what to check, with timestamps
vim podcast.json                        # listen, correct, delete each [CHECK]
python3 draft_episode.py approve <id>   # publishes; no deploy needed
```

Never set `reviewed` by hand: it marks the episode without publishing it.

## Updating the drafter (Pi)

```
cd ~/union-buddy && git pull && sudo docker compose -f drafter.compose.yml up -d --build
sudo docker compose -f drafter.compose.yml logs --tail 20 -f
```

It needs `.env.drafter` (copy `.env.drafter.example`) and
`secrets/firestore.json`. Neither is ever committed.

## The files

- `main.py`: the website and the whole answer path
- `draft_episode.py`: drafts, reviews and publishes episodes; `roster.json` holds
  the names captions get wrong
- `time_off.py`, `unionbuddy.app/timeoff.js`: the My time off page. Holidays and hours
  are read out of sections (95) and (104) as loaded, with no model and nothing about
  the contract typed into the code. A table that isn't all there is left off and said
  to be. After loading a new agreement, run `./check timeoff` before deploying
- `unionbuddy.app/books.js`: each book's cover color, for sources. A new book needs a
  line here
- `unionbuddy.app/views.js`: switching between screens. A new screen is one line
- `stub_check.py`, `rate_card.json`: the pay stub checker, "Check my pay stub" on
  the site. After changing a rule in the rate card, set `reviewed` to false until a
  person has read it against the book; the page closes itself until then. Pay stubs
  are never stored or logged
  `unionbuddy.app/stub-pdf.js` reads the statement's PDF in the member's browser; the
  file is never sent. `unionbuddy.app/pdfjs/` is Mozilla's PDF.js 6.5.438, unmodified
- `pdf_to_markdown.py`, `lma_to_markdown.py`, `chunk_markdown.py`,
  `embed_to_firestore.py`: turn the books into the index;
  `load-benefit-books.sh` runs them in order
- `connected_language.py` and `.json`: the UAW's own cross-reference table
- `eval.py`, `probe_*.py`, `show_*.py`, `find_text.py`: how answers are measured
  and debugged
- `unionbuddy.app/`: the web page
- `firestore.rules`: pasted into the Firebase console by hand when it changes

## Never commit

The contract PDFs, `chunks.json`, `contract.md`, `lma.md`, `local1700.md`,
anything in `secrets/`, or an API key.
