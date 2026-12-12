"""Azure Functions (Python v2 model): keep the search index in sync with the corpus container.

Thin wrapper: all logic lives in `citewise.sync`. Runs nightly, and on demand via
POST /api/sync (function key). Identity-based: no storage or search keys.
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
