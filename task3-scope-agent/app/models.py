from pydantic import BaseModel, Field


class ScopeItem(BaseModel):
    item_id: str
    title: str
    description: str
    solved_by_existing_setting: bool = False
    setting_reference: str | None = None
    estimated_hours: float = Field(ge=0.0)


class ScopePackage(BaseModel):
    project_id: str
    version: int
    approved_by_human: bool = False
    scope_of_work: list[ScopeItem]
    total_estimated_hours: float
    client_proposal_summary: str


class FollowUpScopeRequest(BaseModel):
    project_id: str
    follow_up_transcript: str = Field(..., min_length=10)
    mark_out_of_scope_keywords: list[str] = Field(
        default_factory=lambda: ["custom", "new integration", "redesign", "extra"]
    )