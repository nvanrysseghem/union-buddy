"""Union Buddy chat backend.

Answers members' questions about the UAW-Stellantis contract with the Gemini API.
The contract lives in a Gemini File Search store. For each question, Gemini
searches the store, answers from the passages it finds, and returns citations
with page numbers, which are added to the end of the answer.

This replaces the earlier OpenAI (GPT-4 + embeddings) and Vertex AI Vector
Search pipeline. Nothing is billed while the chatbot sits idle; each question
costs a fraction of a cent.

Settings come from environment variables (see README.md for the full list):
    GEMINI_API_KEY     required  Gemini API key (kept in Secret Manager)
    FILE_SEARCH_STORE  required  e.g. fileSearchStores/union-buddy-abc123
    GEMINI_MODEL       optional  defaults to gemini-3.5-flash-lite
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from flask import Flask, jsonify, request
from flask_cors import CORS

DEFAULT_MODEL = "gemini-3.5-flash-lite"
THINKING_LEVELS = ("minimal", "low", "medium", "high")

# ---------------------------------------------------------------------------
# Logging: one JSON object per line, which Cloud Logging reads as structured
# entries with the right severity. Member questions and answers are never
# logged; only sizes, timings and token counts.
# ---------------------------------------------------------------------------


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {"severity": record.levelname, "message": record.getMessage()}
        entry.update(getattr(record, "fields", None) or {})
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


log = logging.getLogger("union_buddy")
if not log.handlers:
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(_JsonFormatter())
    log.addHandler(_handler)
log.setLevel(logging.INFO)


def _fields(**values: Any) -> dict[str, Any]:
    """Structured fields for a log call: log.info("msg", extra=_fields(a=1))."""
    return {"fields": values}


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Settings:
    api_key: str = ""
    store: str = ""
    model: str = DEFAULT_MODEL
    thinking_level: str = "low"  # minimal | low | medium | high; "" = model default
    max_output_tokens: int = 2048
    max_question_chars: int = 2000
    per_client_per_minute: int = 10  # 0 turns the limit off
    daily_question_limit: int = 2000  # per server instance; 0 turns it off
    request_timeout_seconds: float = 45.0

    @property
    def missing(self) -> list[str]:
        names = []
        if not self.api_key:
            names.append("GEMINI_API_KEY")
        if not self.store:
            names.append("FILE_SEARCH_STORE")
        return names

    @property
    def configured(self) -> bool:
        return not self.missing

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env

        def text(name: str, default: str = "") -> str:
            return env.get(name, default).strip()

        def number(name: str, default: float, cast: Callable[[str], Any] = int) -> Any:
            raw = text(name)
            if not raw:
                return default
            try:
                value = cast(raw)
            except ValueError:
                log.warning("Ignoring invalid setting", extra=_fields(setting=name, value=raw))
                return default
            if value < 0:
                log.warning("Ignoring negative setting", extra=_fields(setting=name, value=raw))
                return default
            return value

        store = text("FILE_SEARCH_STORE")
        if store and not store.startswith("fileSearchStores/"):
            store = f"fileSearchStores/{store}"  # accept the bare store ID too

        thinking = text("THINKING_LEVEL", "low").lower()
        if thinking and thinking not in THINKING_LEVELS:
            log.warning("Unknown THINKING_LEVEL; using 'low'", extra=_fields(value=thinking))
            thinking = "low"

        return cls(
            api_key=text("GEMINI_API_KEY") or text("GOOGLE_API_KEY"),
            store=store,
            model=text("GEMINI_MODEL") or DEFAULT_MODEL,
            thinking_level=thinking,
            max_output_tokens=number("MAX_OUTPUT_TOKENS", 2048) or 2048,
            max_question_chars=number("MAX_QUESTION_CHARS", 2000) or 2000,
            per_client_per_minute=number("RATE_LIMIT_PER_MINUTE", 10),
            daily_question_limit=number("DAILY_QUESTION_LIMIT", 2000),
            request_timeout_seconds=number("REQUEST_TIMEOUT_SECONDS", 45.0, float) or 45.0,
        )


# ---------------------------------------------------------------------------
# Prompt and languages
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """\
You are Union Buddy, a friendly and knowledgeable assistant for UAW members covered by the UAW-Stellantis contract.

How to answer:
- Always search the contract with the file search tool first, and answer only from what it finds. Don't answer from general knowledge, and don't guess.
- If the contract doesn't cover the question, say: "This information is not specified in the UAW-Stellantis contract." Then suggest the member check with their union steward or committeeperson.
- Lead with the direct answer, then the details: who is eligible, amounts, deadlines, and exceptions.
- Name the article, section, letter, or appendix the answer comes from when the contract text names it. Don't state page numbers; the app adds page references automatically.
- When exact wording matters, quote the key phrase from the contract.
- This is general information about the contract, not legal advice. For a specific dispute or grievance, encourage the member to talk to their steward or committeeperson.

Formatting (the app renders Markdown):
- Keep it focused, usually under 250 words, unless the question needs more.
- Use short paragraphs, bullet lists, and **bold** for key numbers and deadlines.
- Use a Markdown table to compare values, for example by years of seniority.
- Use ## headings only in longer answers.

Keep a professional, friendly tone, and end with one short follow-up question that helps the member dig deeper.
"""

LANGUAGES: dict[str, dict[str, str]] = {
    "en": {"name": "English", "sources": "Sources", "page": "p.", "pages": "pp."},
    "es": {"name": "Spanish", "sources": "Fuentes", "page": "pág.", "pages": "págs."},
    "fr": {"name": "French", "sources": "Sources", "page": "p.", "pages": "p."},
}


def normalize_language(value: Any) -> str:
    """Map the frontend's language setting ('en', 'es', 'fr', 'es-MX', ...) to a key in LANGUAGES."""
    if isinstance(value, str):
        code = value.strip().lower().replace("_", "-").split("-")[0]
        if code in LANGUAGES:
            return code
    return "en"


def build_system_instruction(language: str) -> str:
    if language == "en":
        return SYSTEM_PROMPT
    name = LANGUAGES[language]["name"]
    return (
        SYSTEM_PROMPT + f"\nWrite your whole answer in {name}, including the follow-up question. "
        f"When you quote the contract, keep the original English wording and add a {name} translation in parentheses.\n"
    )


# ---------------------------------------------------------------------------
# Calling Gemini
# ---------------------------------------------------------------------------


def make_gemini_client(settings: Settings, base_url: str | None = None) -> Any:
    """Create the Gemini client. base_url is only for tests."""
    from google import genai
    from google.genai import types

    http_options = types.HttpOptions(
        timeout=int(settings.request_timeout_seconds * 1000),  # milliseconds
        retry_options=types.HttpRetryOptions(attempts=1),  # one quick retry on a transient error
    )
    if base_url:
        http_options.base_url = base_url
    return genai.Client(api_key=settings.api_key, http_options=http_options)


class _LazyClient:
    """Creates the Gemini client on first use, so the server starts even before it's configured."""

    def __init__(self, settings: Settings, factory: Callable[[Settings], Any]):
        self._settings = settings
        self._factory = factory
        self._client: Any = None
        self._lock = threading.Lock()

    def get(self) -> Any:
        if self._client is None:
            with self._lock:
                if self._client is None:
                    self._client = self._factory(self._settings)
        return self._client


def build_request(settings: Settings, question: str, language: str) -> dict[str, Any]:
    generation_config: dict[str, Any] = {"max_output_tokens": settings.max_output_tokens}
    if settings.thinking_level:
        generation_config["thinking_level"] = settings.thinking_level
    return {
        "model": settings.model,
        "input": question,
        "system_instruction": build_system_instruction(language),
        "tools": [{"type": "file_search", "file_search_store_names": [settings.store]}],
        "generation_config": generation_config,
        # Don't keep a copy of members' questions on Google's servers. (Stored
        # interactions are only needed for server-side conversation history.)
        "store": False,
    }


class GeminiStatusError(Exception):
    """Gemini answered, but the interaction ended in a failed state."""

    def __init__(self, status: str):
        super().__init__(f"Interaction ended with status {status!r}")
        self.interaction_status = status


@dataclass
class ChatResult:
    answer: str
    sources: list[dict[str, Any]] = field(default_factory=list)
    status: str = "completed"
    usage: dict[str, Any] = field(default_factory=dict)


def ask_gemini(client: Any, settings: Settings, question: str, language: str) -> ChatResult:
    interaction = client.interactions.create(**build_request(settings, question, language))

    status = str(getattr(interaction, "status", None) or "completed")
    if status in ("failed", "cancelled", "budget_exceeded", "requires_action"):
        raise GeminiStatusError(status)

    text, citations = extract_text_and_citations(interaction)
    labels = LANGUAGES[language]
    sources = collect_sources(citations)

    if not text.strip():
        text = {
            "en": "Sorry, I couldn't put an answer together for that one. Try rephrasing your question, "
            "or ask your union steward.",
            "es": "Lo siento, no pude preparar una respuesta. Intente reformular su pregunta "
            "o consulte a su delegado sindical.",
            "fr": "Désolé, je n'ai pas pu préparer de réponse. Essayez de reformuler votre question "
            "ou adressez-vous à votre délégué syndical.",
        }[language]
        sources = []
    elif status == "incomplete":
        text += {
            "en": "\n\n*(This answer was cut short. Try asking about one part at a time.)*",
            "es": "\n\n*(Esta respuesta quedó incompleta. Intente preguntar por una parte a la vez.)*",
            "fr": "\n\n*(Cette réponse est incomplète. Essayez de poser une question à la fois.)*",
        }[language]

    return ChatResult(
        answer=text + format_sources(sources, labels),
        sources=sources,
        status=status,
        usage=_usage(interaction),
    )


def extract_text_and_citations(interaction: Any) -> tuple[str, list[Any]]:
    """Return the final answer text and every file citation attached to it."""
    citations: list[Any] = []
    texts: list[str] = []
    for step in getattr(interaction, "steps", None) or []:
        if getattr(step, "type", None) != "model_output":
            continue
        for block in getattr(step, "content", None) or []:
            if getattr(block, "type", None) != "text":
                continue
            texts.append(getattr(block, "text", "") or "")
            for annotation in getattr(block, "annotations", None) or []:
                if getattr(annotation, "type", None) == "file_citation":
                    citations.append(annotation)
    # output_text is the SDK's own "final answer" (the text after the last tool call).
    text = getattr(interaction, "output_text", None) or "".join(texts)
    return text.strip(), citations


def collect_sources(citations: list[Any]) -> list[dict[str, Any]]:
    """Group citations by document: [{"title": "...", "pages": [12, 45]}, ...]."""
    pages_by_title: dict[str, set[int]] = {}
    for citation in citations:
        title = _citation_title(citation)
        pages = pages_by_title.setdefault(title, set())
        page = getattr(citation, "page_number", None)
        if isinstance(page, int) and page > 0:
            pages.add(page)
    return [{"title": title, "pages": sorted(pages)} for title, pages in pages_by_title.items()]


def format_sources(sources: list[dict[str, Any]], labels: Mapping[str, str]) -> str:
    if not sources:
        return ""
    parts = []
    for source in sources:
        pages = source["pages"]
        if pages:
            label = labels["page"] if len(pages) == 1 else labels["pages"]
            parts.append(f"{source['title']}, {label} {_page_ranges(pages)}")
        else:
            parts.append(source["title"])
    return f"\n\n---\n*{labels['sources']}: {'; '.join(parts)}*"


def _page_ranges(pages: list[int], limit: int = 8) -> str:
    """[3, 4, 5, 9] -> '3–5, 9' (at most `limit` groups)."""
    groups: list[tuple[int, int]] = []
    for page in pages:
        if groups and page == groups[-1][1] + 1:
            groups[-1] = (groups[-1][0], page)
        else:
            groups.append((page, page))
    return ", ".join(f"{a}–{b}" if b > a else str(a) for a, b in groups[:limit])


def _citation_title(citation: Any) -> str:
    title = _metadata_value(getattr(citation, "custom_metadata", None), "title")
    if title:
        return title
    name = (getattr(citation, "file_name", None) or "").strip()
    if name and "/" not in name:  # skip resource paths like fileSearchStores/.../documents/...
        return name[:-4] if name.lower().endswith(".pdf") else name
    return "UAW-Stellantis contract"


def _metadata_value(metadata: Any, key: str) -> str:
    """Read one custom-metadata value, whichever shape the API returns it in."""
    value: Any = None
    if isinstance(metadata, dict):
        value = metadata.get(key)
        if isinstance(value, dict):
            value = value.get("string_value") or value.get("stringValue")
        elif value is None and metadata.get("key") == key:
            value = metadata.get("string_value") or metadata.get("stringValue")
    elif isinstance(metadata, list):
        for entry in metadata:
            entry_key = entry.get("key") if isinstance(entry, dict) else getattr(entry, "key", None)
            if entry_key == key:
                if isinstance(entry, dict):
                    value = entry.get("string_value") or entry.get("stringValue")
                else:
                    value = getattr(entry, "string_value", None)
                break
    return str(value).strip() if value not in (None, "") else ""


def _usage(interaction: Any) -> dict[str, Any]:
    usage = getattr(interaction, "usage", None)
    if usage is None:
        return {}
    return {
        "input_tokens": getattr(usage, "total_input_tokens", None),
        "output_tokens": getattr(usage, "total_output_tokens", None),
        "thought_tokens": getattr(usage, "total_thought_tokens", None),
        "tool_tokens": getattr(usage, "total_tool_use_tokens", None),
    }


# ---------------------------------------------------------------------------
# Cost guardrails: small in-memory limits so a public endpoint can't run up
# the Gemini bill. Counts are per server instance (cloudbuild.yaml caps the
# number of instances), and they reset when an instance restarts.
# ---------------------------------------------------------------------------


class RateLimiter:
    def __init__(self, per_client_per_minute: int, daily_limit: int, clock: Callable[[], float] = time.time):
        self._per_client = per_client_per_minute
        self._daily_limit = daily_limit
        self._clock = clock
        self._lock = threading.Lock()
        self._recent: dict[str, deque[float]] = {}
        self._day = ""
        self._day_count = 0

    def check(self, client_id: str) -> str | None:
        """Record a question. Returns None if allowed, else 'client' or 'daily' (the limit that was hit)."""
        now = self._clock()
        with self._lock:
            day = time.strftime("%Y-%m-%d", time.gmtime(now))
            if day != self._day:
                self._day, self._day_count = day, 0
            if self._daily_limit and self._day_count >= self._daily_limit:
                return "daily"
            if self._per_client:
                recent = self._recent.setdefault(client_id, deque())
                while recent and now - recent[0] >= 60:
                    recent.popleft()
                if len(recent) >= self._per_client:
                    return "client"
                recent.append(now)
                if len(self._recent) > 5000:
                    self._forget_idle(now)
            self._day_count += 1
            return None

    def _forget_idle(self, now: float) -> None:
        for key in [k for k, q in self._recent.items() if not q or now - q[-1] >= 60]:
            del self._recent[key]


def client_id(req: Any) -> str:
    # Browsers call the Cloud Run URL directly, so the first X-Forwarded-For
    # entry is the member's IP. (It can be spoofed, which is why the daily cap
    # exists as the real backstop.)
    first = req.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    return first or req.remote_addr or "unknown"


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------

MESSAGES = {
    "missing_query": "Please type a question.",
    "not_configured": "Union Buddy is being set up and will be back soon.",
    "rate_limited": "You're sending questions faster than I can answer. Please wait a minute and try again.",
    "daily_limit": "Union Buddy has reached today's question limit. Please try again tomorrow.",
    "busy": "Union Buddy is getting a lot of questions right now. Please try again in a minute.",
    "unavailable": "Union Buddy is temporarily unavailable. Please try again in a few minutes.",
    "internal": "Something went wrong on our end. Please try again.",
    "too_large": "That message is too long.",
}


def error_response(http_status: int, code: str, message: str | None = None):
    # Same shape as before ({"error": "<message>"}) plus a machine-readable code.
    return jsonify({"error": message or MESSAGES[code], "code": code}), http_status


def classify_error(exc: BaseException) -> tuple[int, str, str]:
    """Map an exception from the Gemini call to (HTTP status, error code, log detail)."""
    if isinstance(exc, GeminiStatusError):
        return 502, "unavailable", f"Gemini interaction ended with status {exc.interaction_status!r}"

    class_names = {cls.__name__ for cls in type(exc).__mro__}
    status = getattr(exc, "status_code", None)
    if not isinstance(status, int):
        status = getattr(exc, "code", None)
    if not isinstance(status, int):
        status = None

    if (
        "APIConnectionError" in class_names
        or isinstance(exc, (TimeoutError, ConnectionError))
        or (status is None and _is_httpx_error(exc))
    ):
        return 503, "unavailable", "Couldn't reach the Gemini API (network error or timeout)"
    if "APIError" not in class_names and status is None:
        return 500, "internal", "Unexpected error while answering"
    if status == 429:
        return 503, "busy", "Gemini quota or rate limit reached (429); see the Gemini API rate limits in AI Studio"
    if status == 400 and ("API_KEY_INVALID" in str(exc) or "API key not valid" in str(exc)):
        return 503, "unavailable", "Gemini says the API key isn't valid; check the GEMINI_API_KEY secret"
    if status is not None and status < 400:
        return 502, "unavailable", f"Couldn't read Gemini's response (HTTP {status})"
    if status in (401, 403):
        return (
            503,
            "unavailable",
            (
                f"Gemini refused the request ({status}); check GEMINI_API_KEY, and that the File Search "
                "store was created with a key from the same project"
            ),
        )
    if status == 404:
        return 503, "unavailable", "Gemini returned 404; check FILE_SEARCH_STORE and GEMINI_MODEL"
    if status is not None and 400 <= status < 500:
        return 502, "unavailable", f"Gemini rejected the request ({status})"
    return 503, "unavailable", f"Gemini server error ({status})"


def _is_httpx_error(exc: BaseException) -> bool:
    try:
        import httpx
    except ImportError:  # pragma: no cover - httpx ships with google-genai
        return False
    return isinstance(exc, httpx.HTTPError)


# ---------------------------------------------------------------------------
# Flask app
# ---------------------------------------------------------------------------


def create_app(
    settings: Settings | None = None,
    client_factory: Callable[[Settings], Any] | None = None,
    clock: Callable[[], float] = time.time,
) -> Flask:
    settings = settings or Settings.from_env()
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024  # requests are a short JSON body
    CORS(app)

    limiter = RateLimiter(settings.per_client_per_minute, settings.daily_question_limit, clock=clock)
    gemini = _LazyClient(settings, client_factory or make_gemini_client)

    if settings.missing:
        log.warning(
            "Not configured yet: /chat will answer 503 until these settings are added in Cloud Run",
            extra=_fields(missing=settings.missing),
        )

    @app.post("/chat")
    def chat():
        started = time.monotonic()
        payload = request.get_json(silent=True)
        question = payload.get("query") if isinstance(payload, dict) else None
        if not isinstance(question, str) or not question.strip():
            return error_response(400, "missing_query")
        question = question.strip()
        if len(question) > settings.max_question_chars:
            return error_response(
                400,
                "query_too_long",
                f"That question is too long. Please keep it under {settings.max_question_chars:,} characters.",
            )
        if not settings.configured:
            return error_response(503, "not_configured")

        limit_hit = limiter.check(client_id(request))
        if limit_hit == "client":
            return error_response(429, "rate_limited")
        if limit_hit == "daily":
            log.warning("Daily question limit reached", extra=_fields(limit=settings.daily_question_limit))
            return error_response(429, "daily_limit")

        language = normalize_language(payload.get("language"))
        try:
            result = ask_gemini(gemini.get(), settings, question, language)
        except Exception as exc:  # every failure becomes a clean JSON error
            http_status, code, detail = classify_error(exc)
            log.error(
                detail,
                exc_info=(http_status == 500),
                extra=_fields(
                    error_type=type(exc).__name__,
                    error=str(exc)[:300],
                    http_status=http_status,
                    latency_ms=int((time.monotonic() - started) * 1000),
                ),
            )
            return error_response(http_status, code)

        log.info(
            "Answered question",
            extra=_fields(
                latency_ms=int((time.monotonic() - started) * 1000),
                question_chars=len(question),
                answer_chars=len(result.answer),
                language=language,
                model=settings.model,
                status=result.status,
                sources=sum(len(s["pages"]) or 1 for s in result.sources),
                **result.usage,
            ),
        )
        return jsonify({"answer": result.answer, "sources": result.sources})

    @app.get("/health")
    def health():
        return jsonify(
            {
                "status": "healthy",
                "service": "chatbot-backend",
                "configured": settings.configured,
                "model": settings.model,
            }
        )

    @app.errorhandler(413)
    def too_large(_error):
        return error_response(413, "too_large")

    return app


app = create_app()

if __name__ == "__main__":
    # Local development only; Cloud Run starts the app with gunicorn (see Dockerfile).
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))
