import os
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from app.models import FollowUpScopeRequest, ScopeItem, ScopePackage

app = FastAPI(title="Task 3: Meeting to Scope of Work API", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

KNOWLEDGE_BRAIN_URL = os.getenv("KNOWLEDGE_BRAIN_URL", "http://localhost:8001")
PROJECTS: dict[str, ScopePackage] = {}


def chunk_transcript(transcript: str, max_chunks: int = 12) -> list[str]:
    """Handles long transcripts by splitting into clean requirement lines/segments."""
    lines = [line.strip() for line in transcript.splitlines() if len(line.strip()) > 6]
    if lines:
        return lines[:max_chunks]
    return [transcript[i : i + 250].strip() for i in range(0, min(len(transcript), 250 * max_chunks), 250)]


async def product_settings_checker_agent(requirement: str) -> tuple[bool, str | None]:
    """Subagent that checks Task 1 Knowledge Brain for built-in settings before proposing custom code."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                f"{KNOWLEDGE_BRAIN_URL}/ask",
                json={"question": f"Is there a built-in setting or feature for: {requirement}?"},
            )
            if resp.status_code == 200:
                payload = resp.json()
                if payload.get("answered") and payload.get("confidence", 0.0) >= 0.7:
                    citations = payload.get("citations") or []
                    ref_title = citations[0].get("title") if citations else "Existing Help Center Setting"
                    return True, ref_title
    except httpx.HTTPError:
        pass
    return False, None


async def estimator_and_proposal_agent(project_id: str, version: int, items: list[ScopeItem]) -> ScopePackage:
    """Subagent that estimates developer hours and builds a human-gated client proposal."""
    total_hours = round(sum(item.estimated_hours for item in items), 2)
    built_in_count = sum(1 for item in items if item.solved_by_existing_setting)
    custom_count = len(items) - built_in_count
    proposal = (
        f"Proposal v{version} for {project_id}: {len(items)} scope items ({built_in_count} via existing "
        f"product settings at 1.5h each; {custom_count} custom/configuration tasks). Total estimate: "
        f"{total_hours} hrs. Status: Awaiting human approval prior to client delivery."
    )
    return ScopePackage(
        project_id=project_id,
        version=version,
        approved_by_human=False,
        scope_of_work=items,
        total_estimated_hours=total_hours,
        client_proposal_summary=proposal,
    )


@app.post("/scope/initial", response_model=ScopePackage)
async def create_initial_scope(project_id: str, transcript: str) -> ScopePackage:
    segments = chunk_transcript(transcript)
    items: list[ScopeItem] = []

    for idx, seg in enumerate(segments, start=1):
        has_setting, setting_ref = await product_settings_checker_agent(seg)
        hours = 1.5 if has_setting else 6.0
        items.append(
            ScopeItem(
                item_id=f"REQ-{idx:02d}",
                title=seg[:65],
                description=seg,
                solved_by_existing_setting=has_setting,
                setting_reference=setting_ref,
                estimated_hours=hours,
            )
        )

    pkg = await estimator_and_proposal_agent(project_id=project_id, version=1, items=items)
    PROJECTS[project_id] = pkg
    return pkg


@app.post("/scope/followup")
async def update_scope_from_followup(req: FollowUpScopeRequest) -> dict[str, object]:
    existing = PROJECTS.get(req.project_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Initial project scope not found")

    segments = chunk_transcript(req.follow_up_transcript)
    in_scope_updates: list[ScopeItem] = []
    out_of_scope_extra: list[ScopeItem] = []

    for idx, seg in enumerate(segments, start=len(existing.scope_of_work) + 1):
        has_setting, setting_ref = await product_settings_checker_agent(seg)
        is_extra = (not has_setting) and any(kw.lower() in seg.lower() for kw in req.mark_out_of_scope_keywords)
        item = ScopeItem(
            item_id=f"REQ-{idx:02d}",
            title=seg[:65],
            description=seg,
            solved_by_existing_setting=has_setting,
            setting_reference=setting_ref,
            estimated_hours=1.5 if has_setting else 5.0,
        )
        if is_extra:
            out_of_scope_extra.append(item)
        else:
            in_scope_updates.append(item)

    merged_items = existing.scope_of_work + in_scope_updates
    updated_pkg = await estimator_and_proposal_agent(
        project_id=req.project_id,
        version=existing.version + 1,
        items=merged_items,
    )
    PROJECTS[req.project_id] = updated_pkg

    return {
        "project_id": req.project_id,
        "previous_version": existing.version,
        "current_version": updated_pkg.version,
        "approved_by_human": False,
        "changed_or_new_in_scope": in_scope_updates,
        "out_of_scope_quote_separately": out_of_scope_extra,
        "updated_package": updated_pkg,
    }


@app.post("/scope/{project_id}/approve", response_model=ScopePackage)
async def approve_scope(project_id: str) -> ScopePackage:
    pkg = PROJECTS.get(project_id)
    if not pkg:
        raise HTTPException(status_code=404, detail="Project scope not found")
    pkg.approved_by_human = True
    return pkg