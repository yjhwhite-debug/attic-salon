from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.models import AgentConfigPublic, AgentConfigUpdate

router = APIRouter(prefix="/api/agents", tags=["agents"])


@router.get("", response_model=list[AgentConfigPublic])
async def list_agents(request: Request) -> list[AgentConfigPublic]:
    db = request.app.state.db
    agents = await db.list_agents()
    return [a.to_public() for a in agents]


@router.put("/{agent_id}", response_model=AgentConfigPublic)
async def update_agent(
    agent_id: str, payload: AgentConfigUpdate, request: Request
) -> AgentConfigPublic:
    db = request.app.state.db
    updated = await db.update_agent(agent_id, payload)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Agent '{agent_id}' not found.")
    return updated.to_public()
