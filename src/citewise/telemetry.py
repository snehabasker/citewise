"""GenAIOps tracing: OpenTelemetry -> Azure Monitor (App Insights, workspace-based).

On when APPLICATIONINSIGHTS_CONNECTION_STRING is set (Container Apps, Functions, or a laptop
running an Azure eval). Ingestion uses Entra ID, because App Insights has local auth
disabled: the managed identity in Azure, `az login` on a laptop.

What gets recorded:
- one `citewise.ask` span per question: backend, refused, reason, citation and flag counts,
  latency (plus the HTTP and OpenAI client spans underneath from auto-instrumentation);
- Agent Framework's own GenAI spans (agent run, tool calls) when that backend is used;
- `citewise.security` log records -> AppTraces (what the Sentinel rules query).
Question and answer text are not recorded in spans (Properties.question on a security
event is truncated to 200 chars, and only for blocked attacks).
"""

from __future__ import annotations

import logging
import os
from contextlib import contextmanager

_configured = False


def configure(service_name: str = "citewise-api") -> bool:
    """Idempotent. Returns True if telemetry export is on."""
    global _configured
    if _configured:
        return True
    conn = os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING", "").strip()
    if not conn:
        return False
    from azure.identity import DefaultAzureCredential
    from azure.monitor.opentelemetry import configure_azure_monitor

    os.environ.setdefault("OTEL_SERVICE_NAME", service_name)
    configure_azure_monitor(connection_string=conn, credential=DefaultAzureCredential(),
                            logger_name="citewise")
    logging.getLogger("citewise").setLevel(logging.INFO)
    try:  # Agent Framework emits OpenTelemetry GenAI spans when enabled
        from agent_framework.observability import enable_instrumentation

        enable_instrumentation(enable_sensitive_data=False)
    except Exception:  # noqa: S110 - optional: not installed in every environment
        pass
    _configured = True
    return True


@contextmanager
def ask_span(backend: str):
    """Span around one question (None when OpenTelemetry isn't installed: offline runs)."""
    try:
        from opentelemetry import trace
    except ImportError:
        yield None
        return
    with trace.get_tracer("citewise").start_as_current_span("citewise.ask") as span:
        span.set_attribute("citewise.backend", backend)
        yield span


def record(span, answer) -> None:
    if span is None:
        return
    span.set_attribute("citewise.refused", answer.refused)
    span.set_attribute("citewise.reason", answer.reason or "")
    span.set_attribute("citewise.citations", len(answer.citations))
    span.set_attribute("citewise.flagged_sources", len(answer.flagged_sources))
    span.set_attribute("citewise.sources_retrieved", len(answer.retrieved))
