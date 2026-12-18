"""The Sentinel rules query fields the app actually emits: renaming an event or a field must
break a test, not a detection."""

import logging
import re

import pytest

from citewise import events
from citewise.config import ROOT

RULES = ROOT / "sentinel" / "rules"
BICEP = (ROOT / "infra" / "sentinel.bicep").read_text(encoding="utf-8")


def kql_files():
    return sorted(RULES.glob("*.kql"))


def test_every_rule_file_is_deployed_and_every_deployed_rule_exists():
    deployed = set(re.findall(r"loadTextContent\('\.\./sentinel/rules/([\w-]+\.kql)'\)", BICEP))
    assert deployed == {p.name for p in kql_files()}


@pytest.mark.parametrize("path", kql_files(), ids=lambda p: p.stem)
def test_rule_queries_known_events_and_fields(path):
    kql = path.read_text(encoding="utf-8")
    used_events = set(re.findall(r'Properties\.event\) == "(\w+)"', kql))
    assert used_events and used_events <= events.EVENTS
    fields = set(re.findall(r"Properties\.(\w+)", kql)) - {"event"}
    assert fields <= {"client", "question", "chunk_id", "error"}


def test_emitted_fields_match_what_rules_read(caplog):
    with caplog.at_level(logging.WARNING, logger=events.LOGGER_NAME):
        events.security_event(events.PROMPT_ATTACK, client="203.0.113.7", question="q")
        events.security_event(events.DOCUMENT_ATTACK, client=None, chunk_id="c1")
        events.security_event(events.SHIELD_ERROR, error="HTTP 503")
    a, b, c = caplog.records
    assert (a.event, a.client, a.question) == ("prompt_attack", "203.0.113.7", "q")
    assert (b.client, b.chunk_id) == ("unknown", "c1")
    assert c.error == "HTTP 503"


def test_entity_columns_exist_in_the_burst_rule():
    kql = (RULES / "prompt-attack-burst.kql").read_text(encoding="utf-8")
    for column in re.findall(r"columnName: '(\w+)'", BICEP):
        assert column in kql


def test_sentinel_rules_create_incidents():
    assert "createIncident: true" in BICEP
    assert "Microsoft.SecurityInsights/onboardingStates" in BICEP


def test_ask_span_records_the_outcome(chunks):
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from citewise.config import Settings
    from citewise.factory import Pipeline
    from citewise.llm.extractive import ExtractiveAnswerer
    from citewise.search.local import LocalBM25

    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("t")

    import opentelemetry.trace as ot

    orig = ot.get_tracer
    ot.get_tracer = lambda *a, **k: tracer
    try:
        Pipeline(Settings(), LocalBM25(chunks), ExtractiveAnswerer()).ask("hotel rate Paris")
    finally:
        ot.get_tracer = orig
    (span,) = exporter.get_finished_spans()
    assert span.name == "citewise.ask"
    assert span.attributes["citewise.backend"] == "extractive"
    assert span.attributes["citewise.refused"] is False
    assert span.attributes["citewise.citations"] == 1


def test_telemetry_is_off_without_a_connection_string(monkeypatch):
    from citewise import telemetry

    monkeypatch.delenv("APPLICATIONINSIGHTS_CONNECTION_STRING", raising=False)
    monkeypatch.setattr(telemetry, "_configured", False)
    assert telemetry.configure() is False
