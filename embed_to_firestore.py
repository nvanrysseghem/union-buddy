#!/usr/bin/env python3
"""
Embed chunks.json into Firestore, and test retrieval against it.

    pip install openai google-cloud-firestore
    export OPENAI_API_KEY=sk-...

Load the contract:
    python embed_to_firestore.py load chunks.json

Check it worked:
    python embed_to_firestore.py query "how many bereavement days for a grandparent"

THE ONE RULE: the model that loads the chunks and the model that embeds a
question must be the same. This script records the model it used in a
_meta document and refuses to query with a different one, so a mismatch
fails loudly instead of returning quiet nonsense.
"""

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

try:
    from openai import OpenAI
    from google.cloud import firestore
    from google.cloud.firestore_v1.vector import Vector
    from google.cloud.firestore_v1.base_vector_query import DistanceMeasure
    from google.cloud.firestore_v1.base_query import FieldFilter
except ImportError as e:
    sys.exit(f"Missing dependency ({e.name}).  "
             "pip install openai google-cloud-firestore")

COLLECTION = "chunks"
META_DOC = "_meta/embedding"
BATCH_LIMIT = 100          # chunks per embedding request
WRITE_LIMIT = 400          # documents per Firestore batch (hard cap is 500)


# A 429 can mean "slow down" or "you have no money". Only the first is
# worth retrying; the second never resolves on its own.
FATAL = ("no credits", "insufficient_quota", "exceeded your current quota",
         "billing", "invalid_api_key", "incorrect api key")


def embed(client, model, texts, retries=4):
    """Embed a list of texts, retrying only on genuinely transient errors."""
    for attempt in range(retries):
        try:
            r = client.embeddings.create(model=model, input=texts)
            return [d.embedding for d in r.data]
        except Exception as exc:
            msg = str(exc).lower()
            # A 400 is the request being wrong, not the service being busy.
            # Retrying it three times only delays the error and buries the
            # one line that says which input was at fault.
            if "maximum input length" in msg or "badrequest" in type(exc).__name__.lower():
                sys.exit(
                    f"\nOpenAI rejected the request as malformed, so retrying "
                    f"will not help:\n  {exc}\n\n"
                    f"If this names a maximum input length, a chunk is too "
                    f"big: re-run chunk_markdown.py, which caps chunk size, "
                    f"and load again. Chunks already written are kept and "
                    f"will be skipped."
                )
            if any(f in msg for f in FATAL):
                sys.exit(
                    f"\nOpenAI rejected the request and retrying will not help:\n"
                    f"  {exc}\n\n"
                    f"Nothing was written to Firestore. Add credit at "
                    f"https://platform.openai.com/settings/organization/billing/ "
                    f"and run this again — it resumes where it stopped."
                )
            if attempt == retries - 1:
                raise
            wait = 2 ** attempt
            print(f"    API error ({exc.__class__.__name__}), "
                  f"retrying in {wait}s", file=sys.stderr)
            time.sleep(wait)


def get_meta(db):
    snap = db.document(META_DOC).get()
    return snap.to_dict() if snap.exists else None


def cmd_load(args):
    chunks = json.loads(Path(args.chunks).read_text(encoding="utf-8"))
    if not chunks:
        sys.exit("chunks.json is empty")

    # A dry run should work on a laptop with no cloud credentials, so it
    # never opens Firestore and assumes every chunk is new.
    if args.dry_run:
        tokens = sum(c.get("approx_tokens", len(c["text"]) // 4) for c in chunks)
        print(f"{len(chunks)} chunks, ~{tokens:,} tokens with {args.model}")
        print(f"Cost at $0.02/1M tokens: ${tokens / 1_000_000 * 0.02:.4f}")
        print("Dry run — no API call, no Firestore connection, nothing written.")
        return

    client = OpenAI()
    db = firestore.Client(database=args.database)

    meta = get_meta(db)
    if meta and meta.get("model") != args.model and not args.force:
        sys.exit(
            f"This database was loaded with '{meta['model']}' but you passed "
            f"'{args.model}'.\nMixing embedding models returns wrong results "
            f"silently. Re-load everything with --force to switch."
        )

    # Every chunk in one file must come from one document: the source is
    # what scopes the ids and what --prune deletes against.
    sources = {c.get("source", "") for c in chunks}
    if len(sources) > 1:
        sys.exit("This file mixes sources: " + ", ".join(sorted(sources)) +
                 "\nLoad one document at a time.")
    source = sources.pop() if sources else ""

    # One pass over the collection: hashes for the incremental skip, and the
    # source each document came from, for --prune.
    existing, owner = {}, {}
    for snap in db.collection(COLLECTION).select(["hash", "source"]).stream():
        d = snap.to_dict() or {}
        existing[snap.id] = d.get("hash")
        owner[snap.id] = d.get("source", "")
    if args.force:
        existing = {}

    def prune():
        if not args.prune:
            return
        stale = [i for i, src in owner.items()
                 if src == source and i not in {c["id"] for c in chunks}]
        if not stale:
            return
        print(f"Pruning {len(stale)} chunks no longer in {source}")
        batch, pending = db.batch(), 0
        for doc_id in stale:
            batch.delete(db.collection(COLLECTION).document(doc_id))
            pending += 1
            if pending >= WRITE_LIMIT:
                batch.commit(); batch, pending = db.batch(), 0
        if pending:
            batch.commit()

    todo = []
    for c in chunks:
        h = hashlib.sha256(c["text"].encode("utf-8")).hexdigest()[:16]
        if existing.get(c["id"]) != h:
            todo.append((c, h))

    print(f"{len(chunks)} chunks in file, {len(todo)} need embedding")
    if not todo:
        prune()
        print("Nothing to do — Firestore is already up to date.")
        return

    tokens = sum(c.get("approx_tokens", len(c["text"]) // 4) for c, _ in todo)
    print(f"~{tokens:,} tokens with {args.model}")

    written = 0
    for i in range(0, len(todo), BATCH_LIMIT):
        window = todo[i:i + BATCH_LIMIT]
        vectors = embed(client, args.model, [c["text"] for c, _ in window])

        batch = db.batch()
        pending = 0
        for (c, h), v in zip(window, vectors):
            ref = db.collection(COLLECTION).document(c["id"])
            batch.set(ref, {
                "text": c["text"],
                "citation": c.get("citation", ""),
                "heading_path": c.get("heading_path", []),
                "page": c.get("page"),
                "source": c.get("source", ""),
                "hash": h,
                "embedding": Vector(v),
            })
            pending += 1
            if pending >= WRITE_LIMIT:
                batch.commit()
                batch = db.batch()
                pending = 0
        if pending:
            batch.commit()

        written += len(window)
        print(f"  {written}/{len(todo)}", end="\r", file=sys.stderr)

    print(file=sys.stderr)
    prune()

    # chunk_count is the whole collection, not this file, so it stays true
    # once more than one document is loaded.
    counts = dict((meta or {}).get("sources", {}))
    counts[source] = len(chunks)
    db.document(META_DOC).set({
        "model": args.model,
        "dimensions": len(vectors[0]),
        "sources": counts,
        "chunk_count": sum(counts.values()),
        "loaded_at": firestore.SERVER_TIMESTAMP,
    })

    print(f"Loaded {written} chunks, {len(vectors[0])} dimensions.")
    print("\nNow spot-check it:")
    print(f'  python {Path(sys.argv[0]).name} query "<a question you know the answer to>"')


def cmd_query(args):
    db = firestore.Client(database=args.database)
    meta = get_meta(db)
    if not meta:
        sys.exit("No embeddings loaded yet. Run the 'load' command first.")

    model = meta["model"]
    if args.model and args.model != model:
        sys.exit(f"Index was built with '{model}'. Query it with that, "
                 f"not '{args.model}'.")

    client = OpenAI()
    qv = embed(client, model, [args.question])[0]

    results = db.collection(COLLECTION).find_nearest(
        vector_field="embedding",
        query_vector=Vector(qv),
        distance_measure=DistanceMeasure.COSINE,
        limit=args.k,
    ).get()

    if not results:
        print("No results. Is the vector index built? Check:")
        print("  gcloud firestore indexes composite list")
        return

    print(f'Q: {args.question}\n')
    for n, snap in enumerate(results, 1):
        d = snap.to_dict()
        page = f", p.{d['page']}" if d.get("page") else ""
        print(f"{n}. {d.get('citation', '(no citation)')}{page}")
        # Keep line breaks: collapsing them turns a Markdown table back
        # into the run-on text this pipeline exists to avoid, and makes a
        # correct chunk look broken.
        lines = [ln.rstrip() for ln in d["text"].splitlines() if ln.strip()]
        shown, budget = [], 400
        for ln in lines[1:]:                 # line 0 is the citation again
            if budget <= 0:
                shown.append("   ...")
                break
            shown.append("   " + ln[:160] + ("..." if len(ln) > 160 else ""))
            budget -= len(ln)
        print("\n".join(shown) + "\n")


def cmd_sources(args):
    """Show what the collection holds.

    --prune only removes chunks of the source being loaded, so a document
    filed under a label nothing loads any more is invisible to it. That
    happened: the national agreement's first load used a different source
    string, and 273 superseded copies stayed behind and kept being
    retrieved, answering holiday questions with the wrong year. Being able
    to see the collection is what makes that findable.
    """
    db = firestore.Client(database=args.database)
    counts, ids = {}, {}
    for snap in db.collection(COLLECTION).select(["source"]).stream():
        src = (snap.to_dict() or {}).get("source") or "(no source)"
        counts[src] = counts.get(src, 0) + 1
        ids.setdefault(src, snap.id)

    if not counts:
        print("The collection is empty.")
        return
    width = max(len(s) for s in counts)
    print(f"{'source':{width}}  {'chunks':>6}  example id")
    for src in sorted(counts, key=lambda k: -counts[k]):
        print(f"{src:{width}}  {counts[src]:6}  {ids[src]}")
    print(f"\n{sum(counts.values())} chunks across {len(counts)} sources")


def cmd_forget(args):
    """Delete every chunk of one source."""
    db = firestore.Client(database=args.database)
    doomed = [snap.id for snap in
              db.collection(COLLECTION)
                .where(filter=FieldFilter("source", "==", args.source))
                .select([]).stream()]
    if not doomed:
        sys.exit(f"No chunks have source {args.source!r}. "
                 f"Run the sources command to see the exact labels.")

    print(f"{len(doomed)} chunks have source {args.source!r}.")
    if not args.yes:
        if input("Delete them? [y/N] ").strip().lower() not in ("y", "yes"):
            sys.exit("Nothing deleted.")

    batch, pending = db.batch(), 0
    for doc_id in doomed:
        batch.delete(db.collection(COLLECTION).document(doc_id))
        pending += 1
        if pending >= WRITE_LIMIT:
            batch.commit(); batch, pending = db.batch(), 0
    if pending:
        batch.commit()
    print(f"Deleted {len(doomed)} chunks.")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--database", default="(default)",
                    help="Firestore database id (default: '(default)')")
    ap.add_argument("--model", default=None,
                    help="embedding model (default: text-embedding-3-small)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_load = sub.add_parser("load", help="embed chunks.json into Firestore")
    p_load.add_argument("chunks", type=Path)
    p_load.add_argument("--dry-run", action="store_true",
                        help="report what would be sent, call no API")
    p_load.add_argument("--prune", action="store_true",
                        help="delete chunks of this source that are no longer "
                             "in the file (use after re-splitting a document)")
    p_load.add_argument("--force", action="store_true",
                        help="re-embed everything, including unchanged chunks")
    p_load.set_defaults(func=cmd_load)

    p_s = sub.add_parser("sources",
                         help="what is actually in the collection, by source")
    p_s.add_argument("--database", default="(default)")
    p_s.set_defaults(func=cmd_sources)

    p_f = sub.add_parser("forget",
                         help="delete every chunk of one source")
    p_f.add_argument("--source", required=True,
                     help="exact source label, as shown by the sources command")
    p_f.add_argument("--database", default="(default)")
    p_f.add_argument("--yes", action="store_true", help="skip the confirmation")
    p_f.set_defaults(func=cmd_forget)

    p_q = sub.add_parser("query", help="retrieve against the loaded chunks")
    p_q.add_argument("question")
    p_q.add_argument("-k", type=int, default=3, help="how many chunks (default 3)")
    p_q.set_defaults(func=cmd_query)

    args = ap.parse_args()
    if args.cmd == "load" and not args.model:
        args.model = "text-embedding-3-small"

    if not os.environ.get("OPENAI_API_KEY"):
        sys.exit("OPENAI_API_KEY is not set.")

    args.func(args)


if __name__ == "__main__":
    main()
