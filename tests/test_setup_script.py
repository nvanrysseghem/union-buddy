import importlib.util
from types import SimpleNamespace

import pytest
from google.genai import interactions as gi

from conftest import ROOT

spec = importlib.util.spec_from_file_location("setup_file_search", ROOT / "scripts" / "setup_file_search.py")
setup_script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup_script)


class FakeOperations:
    def get(self, operation):
        return SimpleNamespace(done=True, error=None, response=SimpleNamespace(document_name=operation.document))


class FakeStores:
    def __init__(self, existing=()):
        self.existing = list(existing)
        self.created = []
        self.uploads = []
        self.documents = SimpleNamespace(list=lambda parent: [])

    def list(self):
        return list(self.existing)

    def create(self, config):
        store = SimpleNamespace(name="fileSearchStores/union-buddy-abc123", display_name=config["display_name"])
        self.created.append(config)
        return store

    def upload_to_file_search_store(self, file_search_store_name, file, config):
        self.uploads.append({"store": file_search_store_name, "file": file, "config": config})
        return SimpleNamespace(done=False, document=f"{file_search_store_name}/documents/doc1")


class FakeInteractions:
    def __init__(self):
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return gi.Interaction.model_validate(
            {
                "status": "completed",
                "output_text": "You get 100 hours of vacation (Article 7).",
                "steps": [
                    {
                        "type": "model_output",
                        "content": [
                            {
                                "type": "text",
                                "text": "You get 100 hours of vacation (Article 7).",
                                "annotations": [
                                    {
                                        "type": "file_citation",
                                        "file_name": "x",
                                        "page_number": 88,
                                        "custom_metadata": {"title": "UAW-Stellantis contract"},
                                    }
                                ],
                            }
                        ],
                    }
                ],
            }
        )


class FakeClient:
    def __init__(self, existing=()):
        self.file_search_stores = FakeStores(existing)
        self.operations = FakeOperations()
        self.interactions = FakeInteractions()


@pytest.fixture
def contract_pdf(tmp_path):
    path = tmp_path / "Stellantis_National_Hourly.pdf"
    path.write_bytes(b"%PDF-1.4 test")
    return path


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(setup_script.time, "sleep", lambda seconds: None)


def test_setup_creates_store_uploads_and_tests(contract_pdf, capsys):
    client = FakeClient()
    assert setup_script.main(["setup", str(contract_pdf), "--meta", "doc_type=national_agreement"], client=client) == 0

    stores = client.file_search_stores
    assert stores.created == [{"display_name": "union-buddy", "embedding_model": "models/gemini-embedding-2"}]
    (upload,) = stores.uploads
    assert upload["store"] == "fileSearchStores/union-buddy-abc123"
    assert upload["file"] == str(contract_pdf)
    assert upload["config"]["display_name"] == "UAW-Stellantis contract"
    assert upload["config"]["mime_type"] == "application/pdf"
    assert upload["config"]["custom_metadata"] == [
        {"key": "title", "string_value": "UAW-Stellantis contract"},
        {"key": "doc_type", "string_value": "national_agreement"},
    ]
    assert "chunking_config" not in upload["config"]

    (question,) = client.interactions.calls
    assert question["tools"] == [
        {"type": "file_search", "file_search_store_names": ["fileSearchStores/union-buddy-abc123"]}
    ]
    assert question["store"] is False

    out = capsys.readouterr().out
    assert "Cited: UAW-Stellantis contract, page 88" in out
    assert "FILE_SEARCH_STORE = fileSearchStores/union-buddy-abc123" in out


def test_setup_refuses_to_create_a_duplicate_store(contract_pdf):
    existing = SimpleNamespace(name="fileSearchStores/union-buddy-old", display_name="union-buddy")
    client = FakeClient(existing=[existing])
    with pytest.raises(SystemExit) as stopped:
        setup_script.main(["setup", str(contract_pdf)], client=client)
    assert "fileSearchStores/union-buddy-old" in str(stopped.value)
    assert client.file_search_stores.created == []

    setup_script.main(["setup", str(contract_pdf), "--new", "--skip-test"], client=client)
    assert len(client.file_search_stores.created) == 1


def test_add_uses_filename_titles_and_chunking(tmp_path):
    first = tmp_path / "Job_Descriptions.pdf"
    second = tmp_path / "local-agreement.txt"
    first.write_bytes(b"%PDF")
    second.write_text("text")
    client = FakeClient()
    setup_script.main(
        ["add", str(first), str(second), "--store", "union-buddy-abc123"]
        + ["--meta", "plant=Warren Truck", "--chunk-tokens", "300"],
        client=client,
    )
    uploads = client.file_search_stores.uploads
    assert [u["store"] for u in uploads] == ["fileSearchStores/union-buddy-abc123"] * 2
    assert [u["config"]["display_name"] for u in uploads] == ["Job Descriptions", "local-agreement"]
    assert uploads[0]["config"]["custom_metadata"][1] == {"key": "plant", "string_value": "Warren Truck"}
    assert uploads[0]["config"]["chunking_config"] == {
        "white_space_config": {"max_tokens_per_chunk": 300, "max_overlap_tokens": 30}
    }
    assert uploads[1]["config"]["mime_type"] == "text/plain"


@pytest.mark.parametrize("bad", ["plant", "=Warren", "plant=", "title=Something"])
def test_bad_metadata_is_rejected(bad):
    with pytest.raises(SystemExit):
        setup_script.parse_meta([bad])


def test_missing_file_and_title_with_many_files(tmp_path):
    client = FakeClient()
    with pytest.raises(SystemExit, match="File not found"):
        setup_script.main(["add", str(tmp_path / "nope.pdf"), "--store", "s"], client=client)
    with pytest.raises(SystemExit, match="one file at a time"):
        setup_script.main(["add", "a.pdf", "b.pdf", "--store", "s", "--title", "T"], client=client)


def test_setup_checks_files_before_creating_a_store(tmp_path):
    client = FakeClient()
    with pytest.raises(SystemExit, match="File not found"):
        setup_script.main(["setup", str(tmp_path / "typo.pdf")], client=client)
    assert client.file_search_stores.created == []


def test_setup_still_prints_the_store_if_the_test_question_fails(contract_pdf, capsys):
    client = FakeClient()

    def broken(**kwargs):
        raise RuntimeError("model busy")

    client.interactions.create = broken
    assert setup_script.main(["setup", str(contract_pdf)], client=client) == 0
    captured = capsys.readouterr()
    assert "test question didn't work" in captured.err
    assert "FILE_SEARCH_STORE = fileSearchStores/union-buddy-abc123" in captured.out


def test_api_errors_print_one_readable_line(contract_pdf, capsys):
    class ClientError(Exception):
        pass

    client = FakeClient()

    def refuse(**kwargs):
        raise ClientError("400 INVALID_ARGUMENT. API key not valid. Please pass a valid API key.")

    client.file_search_stores.upload_to_file_search_store = refuse
    assert setup_script.main(["add", str(contract_pdf), "--store", "s"], client=client) == 1
    err = capsys.readouterr().err
    assert "API key isn't valid" in err
    assert "Traceback" not in err


def test_missing_api_key(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="GEMINI_API_KEY isn't set"):
        setup_script.get_client()
