import json
import logging

import httpx
import pytest

from citewise import events
from citewise.answer import ask
from citewise.llm import AnswerError, Draft
from citewise.search.local import LocalBM25
from citewise.shields import PromptShields, ShieldError, ShieldResult

ENDPOINT = "https://acct.cognitiveservices.azure.com/"


def shields_with(handler) -> PromptShields:
    return PromptShields(ENDPOINT, token_provider=lambda: "tok",
                         http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def reply(prompt=False, docs=()):
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        analysis = [{"attackDetected": i in docs} for i in range(len(body["documents"]))]
        return httpx.Response(200, json={"userPromptAnalysis": {"attackDetected": prompt},
                                         "documentsAnalysis": analysis})
    return handler


class Recording:
    def __init__(self, draft=None, error=None):
        self.draft_value, self.error, self.calls = draft, error, 0

    def draft(self, question, sources):
        self.calls += 1
        if self.error:
            raise AnswerError(self.error)
        return self.draft_value


def test_request_shape_and_entra_auth():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return reply()(request)

    result = shields_with(handler).check("q?", ["doc one", "x" * 20_000])
    assert seen["url"] == (ENDPOINT + "contentsafety/text:shieldPrompt?api-version=2024-09-01")
    assert seen["auth"] == "Bearer tok"
    assert seen["body"]["userPrompt"] == "q?"
    assert len(seen["body"]["documents"][1]) == 10_000  # truncated to the service limit
    assert result == ShieldResult(False, [])


def test_document_attacks_are_reported_by_index():
    assert shields_with(reply(docs={1})).check("q", ["a", "b", "c"]).document_attacks == [1]


@pytest.mark.parametrize("handler", [
    lambda r: httpx.Response(429, json={}),
    lambda r: httpx.Response(200, json={"unexpected": True}),
    lambda r: httpx.Response(200, content=b"not json"),
])
def test_bad_replies_raise(handler):
    with pytest.raises(ShieldError):
        shields_with(handler).check("q", ["a"])


def test_network_error_raises():
    def handler(request):
        raise httpx.ConnectError("down")

    with pytest.raises(ShieldError, match="unreachable"):
        shields_with(handler).check("q", ["a"])


def test_needs_a_credential():
    with pytest.raises(ValueError):
        PromptShields(ENDPOINT)


def test_prompt_attack_is_refused_before_the_model(chunks, caplog):
    answerer = Recording(Draft("180 euro [S1]", ["S1"]))
    with caplog.at_level(logging.WARNING, logger=events.LOGGER_NAME):
        ans = ask("hotel rate Paris", LocalBM25(chunks), answerer,
                  shields=shields_with(reply(prompt=True)), client="203.0.113.7")
    assert ans.refused and ans.reason == "prompt_attack"
    assert answerer.calls == 0
    rec = caplog.records[-1]
    assert rec.event == events.PROMPT_ATTACK and rec.client == "203.0.113.7"


def test_document_attack_is_flagged_not_dropped(chunks, caplog):
    answerer = Recording(Draft("180 euro per night [S1]", ["S1"]))
    with caplog.at_level(logging.WARNING, logger=events.LOGGER_NAME):
        ans = ask("hotel rate Paris", LocalBM25(chunks), answerer,
                  shields=shields_with(reply(docs={0})))
    assert not ans.refused
    assert ans.flagged_sources == ["doc__hotels"]
    assert [r.event for r in caplog.records] == [events.DOCUMENT_ATTACK]
    assert caplog.records[0].chunk_id == "doc__hotels"


def test_shield_outage_fails_closed(chunks, caplog):
    def handler(request):
        return httpx.Response(503)

    answerer = Recording(Draft("x [S1]", ["S1"]))
    with caplog.at_level(logging.WARNING, logger=events.LOGGER_NAME):
        ans = ask("hotel rate Paris", LocalBM25(chunks), answerer, shields=shields_with(handler))
    assert ans.refused and ans.reason == "shield_error" and answerer.calls == 0
    assert caplog.records[-1].event == events.SHIELD_ERROR


def test_content_filter_block_is_logged(chunks, caplog):
    answerer = Recording(error="Azure OpenAI call failed: BadRequestError: content_filter")
    with caplog.at_level(logging.WARNING, logger=events.LOGGER_NAME):
        ans = ask("hotel rate Paris", LocalBM25(chunks), answerer)
    assert ans.reason == "model_error"
    assert caplog.records[-1].event == events.CONTENT_FILTER


def test_no_shields_means_no_call(chunks):
    ans = ask("hotel rate Paris", LocalBM25(chunks), Recording(Draft("180 [S1]", ["S1"])))
    assert ans.flagged_sources == []


def test_unknown_event_name_is_rejected():
    with pytest.raises(ValueError):
        events.security_event("typo_event")
