"""HTTP API (the Container Apps workload): POST /ask, GET /healthz."""

from __future__ import annotations

from contextlib import asynccontextmanager
from functools import lru_cache

from fastapi import Depends, FastAPI, Request
from pydantic import BaseModel, Field

from citewise import __version__
from citewise.config import Settings
from citewise.factory import Pipeline, build_pipeline


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class CitationOut(BaseModel):
    sid: str
    chunk_id: str
    doc_title: str
    section: str
    source: str


class AskResponse(BaseModel):
    answer: str
    refused: bool
    reason: str | None
    citations: list[CitationOut]
    flagged_sources: list[str] = []


@lru_cache(maxsize=1)
def pipeline() -> Pipeline:
    return build_pipeline(Settings.from_env())


@asynccontextmanager
async def lifespan(_: FastAPI):
    from citewise import telemetry

    telemetry.configure("citewise-api")
    pipeline()  # fail at startup, not on the first request
    yield


app = FastAPI(title="citewise", version=__version__, lifespan=lifespan)


@app.get("/healthz")
def healthz() -> dict:
    p = pipeline()
    return {"status": "ok", "search": p.settings.search_backend, "llm": p.settings.llm_backend,
            "prompt_shields": p.shields is not None}


def client_of(request: Request) -> str:
    """Who is asking, for security events: the Entra principal behind Container Apps auth
    if it's on, else the first X-Forwarded-For hop (set by the Container Apps ingress), else
    the socket peer. Logged only on security events (30-day retention, docs/ai-act.md)."""
    principal = request.headers.get("x-ms-client-principal-name")
    if principal:
        return principal
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


@app.post("/ask", response_model=AskResponse)
def ask_endpoint(req: AskRequest, request: Request, p=Depends(pipeline)) -> AskResponse:
    ans = p.ask(req.question, client=client_of(request))
    return AskResponse(
        answer=ans.text, refused=ans.refused, reason=ans.reason,
        citations=[CitationOut(**c.__dict__) for c in ans.citations],
        flagged_sources=ans.flagged_sources,
    )
