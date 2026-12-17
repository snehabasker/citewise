import zipfile
from types import SimpleNamespace

import httpx
import pytest

from citewise.config import ROOT
from citewise.search.azure import AzureSearchIndex, api_key_auth
from citewise.sync import EmptySourceError, chunk_documents, read_markdown_blobs, sync_corpus

DOC = "# Leave\n\n## Annual leave\n\n25 days.\n"


class FakeIndex:
    def __init__(self, existing=()):
        self.ids = set(existing)
        self.created = 0

    def create_or_update_index(self):
        self.created += 1

    def upload(self, chunks):
        chunks = list(chunks)
        self.ids |= {c.id for c in chunks}
        return len(chunks)

    def list_ids(self):
        return set(self.ids)

    def delete(self, ids):
        ids = set(ids)
        self.ids -= ids
        return len(ids)


def test_sync_upserts_and_deletes_stale_chunks():
    index = FakeIndex(existing={"old-policy__overview", "leave__annual-leave"})
    result = sync_corpus({"leave.md": DOC}, index)
    assert result == {"documents": 1, "uploaded": 1, "deleted": 1}
    assert index.ids == {"leave__annual-leave"}


def test_sync_is_idempotent():
    index = FakeIndex()
    sync_corpus({"leave.md": DOC}, index)
    assert sync_corpus({"leave.md": DOC}, index)["deleted"] == 0


def test_empty_source_never_wipes_the_index():
    index = FakeIndex(existing={"leave__annual-leave"})
    with pytest.raises(EmptySourceError):
        sync_corpus({"notes.txt": "x"}, index)
    assert index.ids == {"leave__annual-leave"} and index.created == 0


def test_blob_names_with_spaces_and_folders_become_valid_ids():
    chunks = chunk_documents({"hr/My Leave Policy.md": DOC})
    assert chunks[0].id == "my-leave-policy__annual-leave"
    assert chunks[0].source == "My Leave Policy.md"


def test_read_markdown_blobs_skips_other_files():
    blobs = {"a.md": b"# A\n\ntext", "b.pdf": b"%PDF"}

    class Container:
        def list_blobs(self):
            return [SimpleNamespace(name=n) for n in blobs]

        def download_blob(self, name):
            return SimpleNamespace(readall=lambda: blobs[name])

    assert read_markdown_blobs(Container()) == {"a.md": "# A\n\ntext"}


def test_azure_list_ids_pages_and_delete_batches():
    calls = []

    def handler(request):
        import json
        body = json.loads(request.content)
        calls.append(body)
        if request.url.path.endswith("/docs/search"):
            rows = [{"id": "a"}, {"id": "b"}] if body["skip"] == 0 else [{"id": "c"}]
            return httpx.Response(200, json={"value": rows})
        return httpx.Response(200, json={"value": [{"key": d["id"], "status": True}
                                                   for d in body["value"]]})

    index = AzureSearchIndex("https://s", "i", api_key_auth("k"),
                             client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert index.list_ids(page=2) == {"a", "b", "c"}
    assert index.delete({"a", "b", "c"}, batch_size=2) == 3
    deletes = [c for c in calls if "value" in c]
    assert len(deletes) == 2
    assert deletes[0]["value"][0] == {"@search.action": "delete", "id": "a"}


def test_function_package_contains_app_and_library(tmp_path):
    import importlib.util

    from citewise.config import ROOT

    spec = importlib.util.spec_from_file_location("pkg", ROOT / "scripts" / "package_function.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    names = set(zipfile.ZipFile(mod.package(tmp_path / "function")).namelist())
    assert {"function_app.py", "host.json", "requirements.txt", "citewise/sync.py"} <= names
    assert "citewise/api.py" not in names


def _function_app():
    import importlib.util
    import sys
    import types

    # azure.functions isn't installed in the dev venv: a minimal stand-in for the decorators.
    fake = types.ModuleType("azure.functions")

    class FunctionApp:
        def __getattr__(self, name):
            return lambda *a, **k: (lambda fn: fn)

    fake.FunctionApp = FunctionApp
    fake.AuthLevel = types.SimpleNamespace(FUNCTION="function")
    fake.EventGridEvent = fake.TimerRequest = fake.HttpRequest = fake.HttpResponse = object
    sys.modules.setdefault("azure.functions", fake)
    spec = importlib.util.spec_from_file_location("function_app",
                                                  ROOT / "functions" / "function_app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_only_markdown_in_the_corpus_container_triggers_a_sync():
    is_change = _function_app().is_corpus_change
    subject = "/blobServices/default/containers/corpus/blobs/travel-expenses.md"
    assert is_change("Microsoft.Storage.BlobCreated", subject, "corpus")
    assert is_change("Microsoft.Storage.BlobDeleted", subject, "corpus")
    assert not is_change("Microsoft.Storage.BlobTierChanged", subject, "corpus")
    assert not is_change("Microsoft.Storage.BlobCreated",
                         "/blobServices/default/containers/function-releases/blobs/a.md",
                         "corpus")
    assert not is_change("Microsoft.Storage.BlobCreated",
                         "/blobServices/default/containers/corpus/blobs/notes.txt", "corpus")


def test_event_subscription_targets_the_trigger_and_filters_like_the_code():
    bicep = (ROOT / "infra" / "eventgrid.bicep").read_text(encoding="utf-8")
    assert "/functions/corpus_changed'" in bicep
    assert "'Microsoft.Storage.BlobCreated', 'Microsoft.Storage.BlobDeleted'" in bicep
    assert "subjectEndsWith: '.md'" in bicep
    assert set(_function_app().CORPUS_EVENTS) == {"Microsoft.Storage.BlobCreated",
                                                  "Microsoft.Storage.BlobDeleted"}
