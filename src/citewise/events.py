"""Structured security events -> Python logging -> (azure-monitor-opentelemetry) App Insights.

They land in the Log Analytics table `AppTraces` with `Properties.event` set, which is what
the Sentinel analytics rules in `sentinel/` query. Keep event names and fields stable:
renaming one silently breaks a detection (tests/test_sentinel.py checks the rules use
only names defined here).
"""

from __future__ import annotations

import logging

LOGGER_NAME = "citewise.security"
log = logging.getLogger(LOGGER_NAME)

PROMPT_ATTACK = "prompt_attack"            # Prompt Shields: jailbreak in the question
DOCUMENT_ATTACK = "document_attack"        # Prompt Shields: injection inside a retrieved chunk
SHIELD_ERROR = "shield_error"              # Prompt Shields unavailable
CONTENT_FILTER = "content_filter_block"    # model call blocked by the content filter
EVENTS = frozenset({PROMPT_ATTACK, DOCUMENT_ATTACK, SHIELD_ERROR, CONTENT_FILTER})


def security_event(event: str, *, client: str | None = None, **fields: object) -> None:
    if event not in EVENTS:
        raise ValueError(f"unknown security event {event!r}")
    props = {"event": event, "client": client or "unknown",
             **{k: v if isinstance(v, str | int | float | bool) else str(v)
                for k, v in fields.items()}}
    log.warning("security event %s", event, extra=props)
