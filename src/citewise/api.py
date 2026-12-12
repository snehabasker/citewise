"""HTTP API (the Container Apps workload): POST /ask, GET /healthz."""

from __future__ import annotations

from contextlib import asynccontextmanager
from functools import lru_cache

from fastapi import Depends, FastAPI
from pydantic import BaseModel, Field

from citewise import __version__
from citewise.answer import ask
from citewise.config import Settings
from citewise.factory import build_answerer, build_searcher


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


@lru_cache(maxsize=1)
def pipeline():
    s = Settings.from_env()
    return s, build_searcher(s), build_answerer(s)


@asynccontextmanager
async def lifespan(_: FastAPI):
    pipeline()  # fail at startup, not on the first request
    yield


app = FastAPI(title="citewise", version=__version__, lifespan=lifespan)


@app.get("/healthz")
def healthz() -> dict:
    s, _, _ = pipeline()
    return {"status": "ok", "search": s.search_backend, "llm": s.llm_backend}


@app.post("/ask", response_model=AskResponse)
def ask_endpoint(req: AskRequest, p=Depends(pipeline)) -> AskResponse:
    s, searcher, answerer = p
    ans = ask(req.question, searcher, answerer, s.top_k, s.min_coverage)
    return AskResponse(
        answer=ans.text, refused=ans.refused, reason=ans.reason,
        citations=[CitationOut(**c.__dict__) for c in ans.citations],
    )
