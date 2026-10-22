import json
import logging

import pytest
from google.genai import errors as genai_errors
from google.genai import interactions as gi

import main

CONFIGURED = main.Settings(
    api_key="test-key",
    store="fileSearchStores/test-store",
    per_client_per_minute=0,
    daily_question_limit=0,
)
TITLE = "UAW-Stellantis contract"
CITATIONS = [
    {"file_name": "contract.pdf", "page_number": 112, "custom_metadata": {"title": TITLE}},
    {"file_name": "contract.pdf", "page_number": 45, "custom_metadata": {"title": TITLE}},
    {"file_name": "contract.pdf", "page_number": 46, "custom_metadata": {"title": TITLE}},
]


def make_interaction(text="You get **3 days** of bereavement leave.", citations=(), status="completed"):
    return gi.Interaction.model_validate(
        {
            "id": "int_test",
            "status": status,
            "steps": [
                {"type": "file_search_call", "id": "fs_1"},
                {"type": "file_search_result", "call_id": "fs_1"},
                {
                    "type": "model_output",
                    "content": [
                        {
                            "type": "text",
                            "text": text,
                            "annotations": [{"type": "file_citation", **c} for c in citations],
                        }
                    ],
                },
            ],
            "usage": {"total_input_tokens": 3000, "total_output_tokens": 300, "total_thought_tokens": 50},
        }
    )


class FakeInteractions:
    def __init__(self, result=None, error=None):
        self.result = result if result is not None else make_interaction(citations=CITATIONS)
        self.error = error
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.result


class FakeClient:
    def __init__(self, **kwargs):
        self.interactions = FakeInteractions(**kwargs)


class Clock:
    def __init__(self, now=1_760_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


def make_app(settings=CONFIGURED, fake=None, clock=None):
    fake = fake or FakeClient()
    app = main.create_app(settings, client_factory=lambda _settings: fake, clock=clock or Clock())
    return app.test_client(), fake


def ask(client, query="How many bereavement days do I get?", ip="203.0.113.7", **extra):
    return client.post("/chat", json={"query": query, **extra}, headers={"X-Forwarded-For": ip})


# --- health and configuration -------------------------------------------------


def test_health_reports_configuration():
    client, _ = make_app(main.Settings())
    body = client.get("/health").get_json()
    assert body["status"] == "healthy"
    assert body["service"] == "chatbot-backend"
    assert body["configured"] is False

    client, _ = make_app()
    assert client.get("/health").get_json()["configured"] is True


def test_settings_from_env():
    settings = main.Settings.from_env(
        {
            "GEMINI_API_KEY": " key-with-newline\n",
            "FILE_SEARCH_STORE": "union-buddy-abc123",
            "THINKING_LEVEL": "HIGH",
            "RATE_LIMIT_PER_MINUTE": "0",
            "DAILY_QUESTION_LIMIT": "not a number",
        }
    )
    assert settings.api_key == "key-with-newline"
    assert settings.store == "fileSearchStores/union-buddy-abc123"
    assert settings.model == main.DEFAULT_MODEL
    assert settings.thinking_level == "high"
    assert settings.per_client_per_minute == 0
    assert settings.daily_question_limit == 2000
    assert settings.configured

    assert main.Settings.from_env({}).missing == ["GEMINI_API_KEY", "FILE_SEARCH_STORE"]
    assert main.Settings.from_env({"THINKING_LEVEL": "lots"}).thinking_level == "low"
    assert main.Settings.from_env({"THINKING_LEVEL": ""}).thinking_level == ""


def test_not_configured_returns_friendly_503_without_calling_gemini():
    client, fake = make_app(main.Settings())
    response = ask(client)
    assert response.status_code == 503
    assert response.get_json()["code"] == "not_configured"
    assert fake.interactions.calls == []


# --- input validation -----------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"data": "not json", "content_type": "text/plain"},
        {"json": ["a", "list"]},
        {"json": {}},
        {"json": {"query": ""}},
        {"json": {"query": "   "}},
        {"json": {"query": 42}},
    ],
)
def test_rejects_missing_or_malformed_questions(kwargs):
    client, fake = make_app()
    response = client.post("/chat", **kwargs)
    assert response.status_code == 400
    body = response.get_json()
    assert body == {"error": "Please type a question.", "code": "missing_query"}
    assert fake.interactions.calls == []


def test_rejects_overly_long_question():
    client, fake = make_app(main.Settings(api_key="k", store="fileSearchStores/s", max_question_chars=50))
    response = ask(client, "x" * 51)
    assert response.status_code == 400
    assert response.get_json()["code"] == "query_too_long"
    assert fake.interactions.calls == []


def test_rejects_huge_request_body():
    client, _ = make_app()
    response = client.post("/chat", data="x" * (70 * 1024), content_type="application/json")
    assert response.status_code == 413
    assert response.get_json()["code"] == "too_large"


# --- answering --------------------------------------------------------------------


def test_answers_with_sources_footer():
    client, _ = make_app()
    response = ask(client)
    assert response.status_code == 200
    body = response.get_json()
    assert body["answer"].startswith("You get **3 days** of bereavement leave.")
    assert body["answer"].endswith(f"\n\n---\n*Sources: {TITLE}, pp. 45–46, 112*")
    assert body["sources"] == [{"title": TITLE, "pages": [45, 46, 112]}]


def test_sends_file_search_request_to_gemini():
    client, fake = make_app()
    ask(client, "  How many bereavement days do I get?  ", conversationId="c1", plantLocation="Warren Truck")
    (call,) = fake.interactions.calls
    assert call["model"] == "gemini-3.5-flash-lite"
    assert call["input"] == "How many bereavement days do I get?"
    assert call["store"] is False
    assert call["tools"] == [{"type": "file_search", "file_search_store_names": ["fileSearchStores/test-store"]}]
    assert call["generation_config"] == {"max_output_tokens": 2048, "thinking_level": "low"}
    assert "You are Union Buddy" in call["system_instruction"]
    assert "This information is not specified in the UAW-Stellantis contract." in call["system_instruction"]
    assert "Spanish" not in call["system_instruction"]


def test_blank_thinking_level_uses_model_default():
    settings = main.Settings(api_key="k", store="fileSearchStores/s", thinking_level="")
    request = main.build_request(settings, "q", "en")
    assert request["generation_config"] == {"max_output_tokens": 2048}


def test_answers_in_the_members_language():
    client, fake = make_app()
    body = ask(client, language="es").get_json()
    assert "Write your whole answer in Spanish" in fake.interactions.calls[0]["system_instruction"]
    assert body["answer"].endswith(f"*Fuentes: {TITLE}, págs. 45–46, 112*")


@pytest.mark.parametrize(
    "value, expected",
    [("en", "en"), ("es", "es"), ("ES-mx", "es"), ("fr_CA", "fr"), ("de", "en"), (None, "en"), (3, "en")],
)
def test_normalize_language(value, expected):
    assert main.normalize_language(value) == expected


def test_single_page_and_untitled_sources():
    citations = [
        {"file_name": "Local Agreement.pdf", "page_number": 3},
        {"file_name": "fileSearchStores/s/documents/abc", "page_number": None},
    ]
    client, _ = make_app(fake=FakeClient(result=make_interaction("Answer.", citations)))
    body = ask(client).get_json()
    assert body["sources"] == [
        {"title": "Local Agreement", "pages": [3]},
        {"title": "UAW-Stellantis contract", "pages": []},
    ]
    assert body["answer"].endswith("*Sources: Local Agreement, p. 3; UAW-Stellantis contract*")


def test_answer_without_citations_has_no_footer():
    client, _ = make_app(fake=FakeClient(result=make_interaction("Hello! Ask me about the contract.")))
    body = ask(client).get_json()
    assert body == {"answer": "Hello! Ask me about the contract.", "sources": []}


@pytest.mark.parametrize(
    "metadata, expected",
    [
        ({"title": "Doc A"}, "Doc A"),
        ({"title": {"string_value": "Doc B"}}, "Doc B"),
        ({"key": "title", "string_value": "Doc C"}, "Doc C"),
        ([{"key": "plant", "string_value": "x"}, {"key": "title", "string_value": "Doc D"}], "Doc D"),
        ({"plant": "x"}, ""),
        (None, ""),
    ],
)
def test_metadata_value_shapes(metadata, expected):
    assert main._metadata_value(metadata, "title") == expected


def test_page_ranges():
    assert main._page_ranges([3, 4, 5, 9, 11, 12]) == "3–5, 9, 11–12"
    assert main._page_ranges(list(range(1, 40, 2)), limit=3) == "1, 3, 5"


def test_incomplete_answer_gets_a_note():
    client, _ = make_app(fake=FakeClient(result=make_interaction("Partial answer", status="incomplete")))
    body = ask(client).get_json()
    assert body["answer"].startswith("Partial answer\n\n*(This answer was cut short.")


def test_empty_answer_gets_a_fallback():
    client, _ = make_app(fake=FakeClient(result=make_interaction("", citations=CITATIONS)))
    body = ask(client).get_json()
    assert body["answer"].startswith("Sorry, I couldn't put an answer together")
    assert body["sources"] == []


def test_failed_interaction_is_an_error():
    client, _ = make_app(fake=FakeClient(result=make_interaction("x", status="failed")))
    response = ask(client)
    assert response.status_code == 502
    assert response.get_json()["code"] == "unavailable"


# --- cost guardrails --------------------------------------------------------------


def test_per_client_rate_limit():
    clock = Clock()
    settings = main.Settings(api_key="k", store="fileSearchStores/s", per_client_per_minute=2, daily_question_limit=0)
    client, _ = make_app(settings, clock=clock)
    assert ask(client, ip="198.51.100.1").status_code == 200
    assert ask(client, ip="198.51.100.1, 10.0.0.1").status_code == 200
    limited = ask(client, ip="198.51.100.1")
    assert limited.status_code == 429
    assert limited.get_json()["code"] == "rate_limited"
    assert ask(client, ip="198.51.100.2").status_code == 200  # someone else is fine
    clock.now += 61
    assert ask(client, ip="198.51.100.1").status_code == 200  # window has passed


def test_daily_limit_resets_the_next_day():
    clock = Clock()
    settings = main.Settings(api_key="k", store="fileSearchStores/s", per_client_per_minute=0, daily_question_limit=2)
    client, _ = make_app(settings, clock=clock)
    assert ask(client, ip="198.51.100.1").status_code == 200
    assert ask(client, ip="198.51.100.2").status_code == 200
    capped = ask(client, ip="198.51.100.3")
    assert capped.status_code == 429
    assert capped.get_json()["code"] == "daily_limit"
    clock.now += 24 * 3600
    assert ask(client, ip="198.51.100.3").status_code == 200


def test_invalid_requests_dont_use_up_the_limits():
    settings = main.Settings(api_key="k", store="fileSearchStores/s", per_client_per_minute=1, daily_question_limit=1)
    client, _ = make_app(settings)
    for _ in range(3):
        assert ask(client, "").status_code == 400
    assert ask(client).status_code == 200


# --- errors -----------------------------------------------------------------------


class APIError(Exception):  # same class names the SDK uses
    def __init__(self, status=None):
        super().__init__(f"Error code: {status}")
        self.status_code = status


class APIConnectionError(APIError):
    pass


INVALID_KEY = "API key not valid. Please pass a valid API key."


def test_invalid_key_gets_a_specific_log_hint(caplog):
    error = genai_errors.ClientError(400, {"error": {"code": 400, "message": INVALID_KEY}})
    client, _ = make_app(fake=FakeClient(error=error))
    caplog.set_level(logging.INFO, logger="union_buddy")
    assert ask(client).status_code == 503
    assert any("API key isn't valid" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize(
    "error, http_status, code",
    [
        (APIError(429), 503, "busy"),
        (genai_errors.ClientError(429, {"error": {"code": 429, "message": "quota"}}), 503, "busy"),
        (APIError(401), 503, "unavailable"),
        (APIError(403), 503, "unavailable"),
        (APIError(404), 503, "unavailable"),
        (APIError(400), 502, "unavailable"),
        (genai_errors.ClientError(400, {"error": {"code": 400, "message": INVALID_KEY}}), 503, "unavailable"),
        (APIError(200), 502, "unavailable"),
        (APIError(500), 503, "unavailable"),
        (APIConnectionError(), 503, "unavailable"),
        (TimeoutError("slow"), 503, "unavailable"),
        (ValueError("bug"), 500, "internal"),
    ],
)
def test_gemini_errors_become_clean_json(error, http_status, code):
    client, _ = make_app(fake=FakeClient(error=error))
    response = ask(client)
    assert response.status_code == http_status
    body = response.get_json()
    assert body["code"] == code
    assert body["error"] == main.MESSAGES[code]


def test_logs_never_contain_the_question_or_answer(caplog):
    secret_question = "My supervisor Jane Doe wrote me up for being late on Tuesday, what can I do?"
    caplog.set_level(logging.INFO, logger="union_buddy")

    client, _ = make_app()
    assert ask(client, secret_question).status_code == 200
    client, _ = make_app(fake=FakeClient(error=APIError(429)))
    assert ask(client, secret_question).status_code == 503

    assert caplog.records, "expected log entries"
    for record in caplog.records:
        logged = record.getMessage() + json.dumps(getattr(record, "fields", {}), default=str)
        assert "Jane Doe" not in logged
        assert "bereavement" not in logged
    answered = next(r for r in caplog.records if r.getMessage() == "Answered question")
    assert answered.fields["input_tokens"] == 3000
    assert answered.fields["question_chars"] == len(secret_question)


# --- the real SDK against a local fake of the Gemini API --------------------------


def real_sdk_app(fake_gemini):
    """The app wired to the real google-genai client, pointed at the local fake API."""
    return main.create_app(
        CONFIGURED, client_factory=lambda s: main.make_gemini_client(s, base_url=fake_gemini.base_url)
    )


def test_round_trip_through_the_real_sdk(fake_gemini):
    fake_gemini.replies = [
        (
            200,
            {
                "id": "int_1",
                "status": "completed",
                "model": "gemini-3.5-flash-lite",
                "steps": [
                    {"type": "thought", "signature": "abc"},
                    {"type": "file_search_call", "id": "fs_1"},
                    {"type": "file_search_result", "call_id": "fs_1"},
                    {
                        "type": "model_output",
                        "content": [
                            {
                                "type": "text",
                                "text": "With 10 years of seniority you get **100 hours** of vacation.",
                                "annotations": [
                                    {
                                        "type": "file_citation",
                                        "file_name": "UAW-Stellantis contract",
                                        "page_number": 88,
                                        "custom_metadata": {"title": "UAW-Stellantis contract"},
                                        "start_index": 0,
                                        "end_index": 30,
                                    }
                                ],
                            }
                        ],
                    },
                ],
                "usage": {"total_input_tokens": 3200, "total_output_tokens": 410, "total_thought_tokens": 120},
            },
        )
    ]
    app = real_sdk_app(fake_gemini)
    response = ask(app.test_client(), "How much vacation with 10 years?", language="en")

    assert response.status_code == 200
    assert response.get_json()["answer"] == (
        "With 10 years of seniority you get **100 hours** of vacation."
        "\n\n---\n*Sources: UAW-Stellantis contract, p. 88*"
    )
    (sent,) = fake_gemini.requests
    assert sent["path"] == "/v1beta/interactions"
    assert sent["headers"]["x-goog-api-key"] == "test-key"
    assert sent["body"]["model"] == "gemini-3.5-flash-lite"
    assert sent["body"]["input"] == "How much vacation with 10 years?"
    assert sent["body"]["store"] is False
    assert sent["body"]["tools"] == [
        {"type": "file_search", "file_search_store_names": ["fileSearchStores/test-store"]}
    ]
    assert sent["body"]["generation_config"] == {"max_output_tokens": 2048, "thinking_level": "low"}


def test_real_sdk_retries_once_then_reports_unavailable(fake_gemini):
    fake_gemini.replies = [(503, {"error": {"code": 503, "message": "overloaded", "status": "UNAVAILABLE"}})]
    app = real_sdk_app(fake_gemini)
    response = ask(app.test_client())
    assert response.status_code == 503
    assert response.get_json()["code"] == "unavailable"
    assert len(fake_gemini.requests) == 2  # the first try plus one retry


def test_real_sdk_quota_error_maps_to_busy(fake_gemini):
    fake_gemini.replies = [
        (429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}}),
    ]
    app = real_sdk_app(fake_gemini)
    response = ask(app.test_client())
    assert response.status_code == 503
    assert response.get_json()["code"] == "busy"


def test_real_sdk_bad_store_maps_to_unavailable(fake_gemini):
    fake_gemini.replies = [(404, {"error": {"code": 404, "message": "store not found", "status": "NOT_FOUND"}})]
    app = real_sdk_app(fake_gemini)
    response = ask(app.test_client())
    assert response.status_code == 503
    assert len(fake_gemini.requests) == 1  # 404 isn't retried
