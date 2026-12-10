from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4
from fastapi import FastAPI, HTTPException
from app.crawler import polite_sync_sitemap
from app.models import (
    AskRequest,
    AskResponse,
    Citation,
    EscalationTask,
    ExpertResolutionRequest,
    SyncRequest,
)

app = FastAPI(title="Task 1: Knowledge Brain API", version="0.2.0")
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

ARTICLES: dict[str, dict[str, Any]] = {}
ESCALATIONS: dict[str, EscalationTask] = {}
SYNC_META: dict[str, Any] = {"last_synced_at": None, "last_summary": None}


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "knowledge-brain",
        "active_articles": sum(1 for a in ARTICLES.values() if a.get("active", True)),
        "last_synced_at": SYNC_META["last_synced_at"],
    }


@app.post("/sync")
async def sync_sitemap(req: SyncRequest) -> dict[str, Any]:
    summary = await polite_sync_sitemap(
        sitemap_url=req.sitemap_url,
        existing_articles=ARTICLES,
        max_concurrency=req.max_concurrency,
        delay_seconds=req.delay_seconds,
        checkpoint_path=Path(req.checkpoint_file),
    )
    SYNC_META["last_synced_at"] = datetime.now(timezone.utc).isoformat()
    SYNC_META["last_summary"] = summary
    return {"synced_at": SYNC_META["last_synced_at"], **summary}


@app.post("/ask", response_model=AskResponse)
async def ask_brain(req: AskRequest) -> AskResponse:
    query_tokens = [w.lower().strip("?.,!") for w in req.question.split() if len(w.strip("?.,!")) > 3]
    scored: list[tuple[float, str, dict[str, Any]]] = []

    for url, item in ARTICLES.items():
        if not item.get("active", True):
            continue
        haystack = f"{item.get('title', '')} {item.get('category', '')} {item.get('folder', '')} {item.get('content', '')}".lower()
        hits = sum(1 for tok in query_tokens if tok in haystack)
        if hits > 0:
            score = min(0.95, 0.45 + 0.12 * hits)
            scored.append((score, url, item))

    scored.sort(key=lambda t: t[0], reverse=True)
    top = [t for t in scored if t[0] >= req.min_confidence][:3]

    if not top:
        task_id = f"esc_{uuid4().hex[:8]}"
        ESCALATIONS[task_id] = EscalationTask(
            task_id=task_id,
            question=req.question,
            created_at=datetime.now(timezone.utc),
        )
        return AskResponse(
            answered=False,
            confidence=0.0,
            answer="I do not have enough verified help-center coverage to answer this accurately. A human expert escalation task has been created.",
            citations=[],
            escalation_task_id=task_id,
        )

    citations = [
        Citation(
            article_url=url,
            title=str(item.get("title", url)),
            category=item.get("category"),
            folder=item.get("folder"),
            image_refs=list(item.get("image_refs", [])),
        )
        for _, url, item in top
    ]
    snippets = [str(item.get("content", ""))[:350] for _, _, item in top]
    best_conf = top[0][0]

    return AskResponse(
        answered=True,
        confidence=round(best_conf, 2),
        answer="\n\n".join(snippets),
        citations=citations,
    )


@app.post("/escalations/resolve")
async def resolve_escalation(req: ExpertResolutionRequest) -> dict[str, Any]:
    task = ESCALATIONS.get(req.task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Escalation task not found")

    task.status = "resolved"
    task.expert_answer = req.expert_answer
    synthetic_url = f"https://internal.knowledge-brain/escalations/{req.task_id}"
    ARTICLES[synthetic_url] = {
        "url": synthetic_url,
        "title": f"Expert Answer: {task.question[:70]}",
        "category": req.category,
        "folder": req.folder,
        "content": req.expert_answer,
        "image_refs": [],
        "active": True,
    }
    return {"task_id": req.task_id, "status": "resolved", "indexed_url": synthetic_url}


@app.get("/escalations")
async def list_escalations() -> list[EscalationTask]:
    return list(ESCALATIONS.values())