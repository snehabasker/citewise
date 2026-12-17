"""Azure Functions (Python v2 model): keep the search index in sync with the corpus container.

Thin wrapper: all logic lives in `citewise.sync`. Runs when a corpus blob is created or
deleted (Event Grid system topic on the storage account, infra/eventgrid.bicep), nightly as
a backstop, and on demand via POST /api/sync (function key). Identity-based: no storage or
search keys. Each run is a full sync with pruning, so it is idempotent: a duplicate or
out-of-order event re-applies the same state.
"""

from __future__ import annotations

import json
import logging
import os

import azure.functions as func

app = func.FunctionApp()


def _run() -> dict:
    from azure.identity import DefaultAzureCredential
    from azure.storage.blob import ContainerClient

    from citewise.config import Settings
    from citewise.factory import azure_index
    from citewise.sync import read_markdown_blobs, sync_corpus

    credential = DefaultAzureCredential()
    container = ContainerClient(os.environ["CORPUS_ACCOUNT_URL"],
                                os.environ.get("CORPUS_CONTAINER", "corpus"), credential)
    result = sync_corpus(read_markdown_blobs(container),
                         azure_index(Settings.from_env(load_file=False)))
    logging.info("citewise sync: %s", result)
    return result


CORPUS_EVENTS = {"Microsoft.Storage.BlobCreated", "Microsoft.Storage.BlobDeleted"}


def is_corpus_change(event_type: str, subject: str, container: str) -> bool:
    """Only markdown blobs in the corpus container trigger a sync."""
    return (event_type in CORPUS_EVENTS
            and f"/containers/{container}/blobs/" in subject
            and subject.endswith(".md"))


@app.event_grid_trigger(arg_name="event")
def corpus_changed(event: func.EventGridEvent) -> None:
    container = os.environ.get("CORPUS_CONTAINER", "corpus")
    if not is_corpus_change(event.event_type, event.subject or "", container):
        logging.info("citewise: ignoring %s %s", event.event_type, event.subject)
        return
    logging.info("citewise: %s %s -> sync", event.event_type, event.subject)
    _run()


@app.timer_trigger(schedule="0 0 3 * * *", arg_name="timer", run_on_startup=False)
def nightly_sync(timer: func.TimerRequest) -> None:
    _run()


@app.route(route="sync", methods=["POST"], auth_level=func.AuthLevel.FUNCTION)
def sync_now(req: func.HttpRequest) -> func.HttpResponse:
    try:
        result = _run()
    except Exception as exc:  # report, don't leak a stack trace to the caller
        logging.exception("citewise sync failed")
        return func.HttpResponse(json.dumps({"error": type(exc).__name__}), status_code=500,
                                 mimetype="application/json")
    return func.HttpResponse(json.dumps(result), mimetype="application/json")
