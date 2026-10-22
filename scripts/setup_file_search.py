#!/usr/bin/env python3
"""Load documents into a Gemini File Search store for Union Buddy.

The chatbot answers from whatever is in its File Search store. Run "setup" once
to create the store and load the contract; it prints the store name to put in
Cloud Run as FILE_SEARCH_STORE.

    python3 setup_file_search.py setup Stellantis_National_Hourly.pdf

Later, to add more documents to the same store (a local agreement, job
descriptions, and so on):

    python3 setup_file_search.py add "Local Agreement.pdf" --store fileSearchStores/... \\
        --title "Local 1700 Agreement" --meta plant="Sterling Heights"

Other commands:

    python3 setup_file_search.py list                    # your File Search stores
    python3 setup_file_search.py list --store NAME       # the documents in one store
    python3 setup_file_search.py ask "How much vacation do I get?" --store NAME

Needs the google-genai package (pip install google-genai) and the GEMINI_API_KEY
environment variable. It only depends on google-genai, so you can upload this
one file to Cloud Shell and run it there.
"""

from __future__ import annotations

import argparse
import mimetypes
import os
import sys
import time
from pathlib import Path
from typing import Any

DEFAULT_STORE_NAME = "union-buddy"
DEFAULT_CONTRACT_TITLE = "UAW-Stellantis contract"
DEFAULT_EMBEDDING_MODEL = "models/gemini-embedding-2"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
TEST_QUESTION = "How much vacation time does an employee with 10 years of seniority get?"
MAX_FILE_MB = 100
UPLOAD_TIMEOUT_SECONDS = 30 * 60


def get_client() -> Any:
    api_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    if not api_key:
        raise SystemExit(
            "GEMINI_API_KEY isn't set. In Cloud Shell you can load it from Secret Manager with:\n"
            "  export GEMINI_API_KEY=$(gcloud secrets versions access latest --secret=gemini-api-key)"
        )
    try:
        from google import genai
    except ImportError:
        raise SystemExit("The google-genai package isn't installed. Run: pip install google-genai") from None
    return genai.Client(api_key=api_key)


def normalize_store(name: str) -> str:
    name = name.strip()
    return name if name.startswith("fileSearchStores/") else f"fileSearchStores/{name}"


def parse_meta(pairs: list[str] | None) -> list[dict[str, str]]:
    """["plant=Warren Truck"] -> [{"key": "plant", "string_value": "Warren Truck"}]"""
    entries = []
    for pair in pairs or []:
        key, sep, value = pair.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip()
        if not sep or not key or not value:
            raise SystemExit(f'--meta needs the form key=value (got "{pair}")')
        if key == "title":
            raise SystemExit("Use --title to set a document's title")
        entries.append({"key": key, "string_value": value})
    return entries


def upload_config(title: str, meta: list[dict[str, str]], chunk_tokens: int | None, path: Path) -> dict[str, Any]:
    # The chatbot shows the "title" metadata in each answer's Sources line.
    config: dict[str, Any] = {
        "display_name": title,
        "custom_metadata": [{"key": "title", "string_value": title}, *meta],
    }
    mime_type, _ = mimetypes.guess_type(path.name)
    if mime_type:
        config["mime_type"] = mime_type
    if chunk_tokens:
        config["chunking_config"] = {
            "white_space_config": {
                "max_tokens_per_chunk": chunk_tokens,
                "max_overlap_tokens": max(chunk_tokens // 10, 1),
            }
        }
    return config


def check_file(path: Path) -> float:
    """Exit with a clear message if the file can't be uploaded; return its size in MB."""
    if not path.is_file():
        raise SystemExit(f"File not found: {path}")
    size_mb = path.stat().st_size / 1_000_000
    if size_mb > MAX_FILE_MB:
        raise SystemExit(f"{path.name} is {size_mb:.0f} MB; File Search takes files up to {MAX_FILE_MB} MB.")
    return size_mb


def upload(
    client: Any,
    store: str,
    path: Path,
    title: str,
    meta: list[dict[str, str]],
    chunk_tokens: int | None = None,
    poll_seconds: float = 5.0,
    timeout_seconds: float = UPLOAD_TIMEOUT_SECONDS,
) -> str | None:
    size_mb = check_file(path)
    print(f'Uploading {path.name} ({size_mb:.1f} MB) as "{title}". Indexing can take a few minutes', end="", flush=True)
    operation = client.file_search_stores.upload_to_file_search_store(
        file_search_store_name=store,
        file=str(path),
        config=upload_config(title, meta, chunk_tokens, path),
    )
    started = time.monotonic()
    while not operation.done:
        if time.monotonic() - started > timeout_seconds:
            raise SystemExit(f"\nStill indexing {path.name}. Check on it later with: list --store {store}")
        time.sleep(poll_seconds)
        operation = client.operations.get(operation)
        print(".", end="", flush=True)
    print(flush=True)
    if operation.error:
        raise SystemExit(f"Indexing {path.name} failed: {operation.error}")
    document = getattr(operation.response, "document_name", None) if operation.response else None
    print(f"  Done. {document or ''}".rstrip(), flush=True)
    return document


def ask(client: Any, store: str, question: str, model: str = DEFAULT_MODEL) -> str:
    """Ask one question against the store and print the answer with its citations."""
    print(f'\nQuestion: "{question}"\n', flush=True)
    interaction = client.interactions.create(
        model=model,
        input=question,
        system_instruction=(
            "Search the documents with the file search tool and answer only from what you find. "
            "Name the article or section the answer comes from."
        ),
        tools=[{"type": "file_search", "file_search_store_names": [store]}],
        generation_config={"thinking_level": "low", "max_output_tokens": 2048},
        store=False,
    )
    answer = (getattr(interaction, "output_text", None) or "").strip() or "(no answer text came back)"
    print(answer)

    cited = []
    for step in getattr(interaction, "steps", None) or []:
        if getattr(step, "type", None) != "model_output":
            continue
        for block in getattr(step, "content", None) or []:
            for annotation in getattr(block, "annotations", None) or []:
                if getattr(annotation, "type", None) != "file_citation":
                    continue
                title = _title(getattr(annotation, "custom_metadata", None)) or getattr(annotation, "file_name", None)
                page = getattr(annotation, "page_number", None)
                label = f"{title or 'document'}" + (f", page {page}" if page else "")
                if label not in cited:
                    cited.append(label)
    if cited:
        print("\nCited: " + "; ".join(cited))
    else:
        print("\n(No citations came back. Check that the upload finished with: list --store NAME)")
    return answer


def _title(metadata: Any) -> str:
    """The "title" custom-metadata value from a citation, in whichever shape it comes back."""
    if isinstance(metadata, dict):
        value = metadata.get("title")
        if isinstance(value, dict):
            value = value.get("string_value") or value.get("stringValue")
        return str(value) if value else ""
    for entry in metadata or []:
        if isinstance(entry, dict) and entry.get("key") == "title":
            return str(entry.get("string_value") or entry.get("stringValue") or "")
    return ""


def cmd_setup(args: argparse.Namespace, client: Any) -> None:
    if args.title and len(args.files) > 1:
        raise SystemExit("--title works with one file at a time. Upload the others with the add command.")
    meta = parse_meta(args.meta)
    paths = [Path(name).expanduser() for name in args.files]
    for path in paths:  # check the files before creating anything
        check_file(path)

    existing = [s for s in client.file_search_stores.list() if getattr(s, "display_name", None) == args.store_name]
    if existing and not args.new:
        names = "\n".join(f"  {s.name}" for s in existing)
        raise SystemExit(
            f'You already have a File Search store named "{args.store_name}":\n{names}\n\n'
            "To add files to it, use the add command with --store. To create another one anyway, add --new."
        )

    config: dict[str, Any] = {"display_name": args.store_name}
    if args.embedding_model:
        config["embedding_model"] = args.embedding_model
    store = client.file_search_stores.create(config=config)
    print(f"Created File Search store: {store.name}\n", flush=True)

    for path in paths:
        title = args.title or (DEFAULT_CONTRACT_TITLE if len(paths) == 1 else path.stem.replace("_", " "))
        upload(client, store.name, path, title, meta, args.chunk_tokens)

    if not args.skip_test:
        try:
            ask(client, store.name, TEST_QUESTION, args.model)
        except Exception as exc:  # the store is ready either way; report and carry on
            print(f"\nThe test question didn't work ({type(exc).__name__}: {str(exc)[:300]}).", file=sys.stderr)
            print(f'Try again later with: ask "your question" --store {store.name}', file=sys.stderr)

    print(
        "\nAll set. In Cloud Run, add this environment variable to the cloudrun service:\n\n"
        f"    FILE_SEARCH_STORE = {store.name}\n"
    )


def cmd_add(args: argparse.Namespace, client: Any) -> None:
    if args.title and len(args.files) > 1:
        raise SystemExit("--title works with one file at a time.")
    store = normalize_store(args.store)
    meta = parse_meta(args.meta)
    for name in args.files:
        path = Path(name).expanduser()
        upload(client, store, path, args.title or path.stem.replace("_", " "), meta, args.chunk_tokens)
    print(f"\nAdded {len(args.files)} file(s) to {store}. The chatbot can use them right away.")


def cmd_list(args: argparse.Namespace, client: Any) -> None:
    if args.store:
        store = normalize_store(args.store)
        print(f"Documents in {store}:")
        found = False
        for doc in client.file_search_stores.documents.list(parent=store):
            found = True
            state = getattr(getattr(doc, "state", None), "name", None) or getattr(doc, "state", "")
            size = f"{(doc.size_bytes or 0) / 1_000_000:.1f} MB" if getattr(doc, "size_bytes", None) else ""
            print(f"  {doc.display_name or doc.name}  [{state}]  {size}".rstrip())
            print(f"      {doc.name}")
        if not found:
            print("  (none yet)")
        return

    found = False
    for store in client.file_search_stores.list():
        found = True
        active = getattr(store, "active_documents_count", None) or 0
        pending = getattr(store, "pending_documents_count", None) or 0
        failed = getattr(store, "failed_documents_count", None) or 0
        print(f"{store.display_name or '(no name)'}: {store.name}")
        print(f"    documents: {active} ready, {pending} processing, {failed} failed")
    if not found:
        print("No File Search stores yet. Create one with the setup command.")


def cmd_ask(args: argparse.Namespace, client: Any) -> None:
    ask(client, normalize_store(args.store), args.question, args.model)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Load documents into a Gemini File Search store for Union Buddy.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_upload_options(p: argparse.ArgumentParser) -> None:
        p.add_argument("files", nargs="+", help="PDF (or text/Word) files to upload, up to 100 MB each")
        p.add_argument("--title", help="title shown in the chatbot's Sources line (one file at a time)")
        p.add_argument("--meta", action="append", metavar="KEY=VALUE", help="extra searchable metadata; repeatable")
        p.add_argument("--chunk-tokens", type=int, help="optional chunk size in tokens (default: Google's)")

    p = sub.add_parser("setup", help="create a store, upload the contract, and run a test question")
    add_upload_options(p)
    p.add_argument("--store-name", default=DEFAULT_STORE_NAME, help="store display name (default: union-buddy)")
    p.add_argument("--embedding-model", default=DEFAULT_EMBEDDING_MODEL, help="embedding model for the store")
    p.add_argument("--model", default=DEFAULT_MODEL, help="model for the test question")
    p.add_argument("--new", action="store_true", help="create a store even if one with this name exists")
    p.add_argument("--skip-test", action="store_true", help="don't run the test question")
    p.set_defaults(handler=cmd_setup)

    p = sub.add_parser("add", help="upload more files to an existing store")
    add_upload_options(p)
    p.add_argument("--store", required=True, help="store name, e.g. fileSearchStores/union-buddy-abc123")
    p.set_defaults(handler=cmd_add)

    p = sub.add_parser("list", help="list stores, or the documents in one store")
    p.add_argument("--store", help="show the documents in this store")
    p.set_defaults(handler=cmd_list)

    p = sub.add_parser("ask", help="ask a question against a store")
    p.add_argument("question")
    p.add_argument("--store", required=True)
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.set_defaults(handler=cmd_ask)
    return parser


def main(argv: list[str] | None = None, client: Any = None) -> int:
    args = build_parser().parse_args(argv)
    client = client or get_client()
    try:
        args.handler(args, client)
    except SystemExit:
        raise
    except Exception as exc:  # show API errors as one readable line instead of a traceback
        message = str(exc)
        if "API_KEY_INVALID" in message or "API key not valid" in message:
            message = "Google says the API key isn't valid. Check the gemini-api-key secret."
        print(f"\nError from the Gemini API ({type(exc).__name__}): {message[:500]}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
