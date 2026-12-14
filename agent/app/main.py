from contextlib import asynccontextmanager
import json

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.graph import build_agent


agent = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global agent
    agent = await build_agent()
    yield


app = FastAPI(
    title="AI Incident Commander",
    description="LangGraph-based incident investigation agent",
    lifespan=lifespan,
)


class InvestigationRequest(BaseModel):
    service: str
    window_minutes: int = Field(default=15, ge=1, le=60)


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "agent_initialized": agent is not None,
    }


@app.post("/investigate")
async def investigate(request: InvestigationRequest):
    if agent is None:
        raise HTTPException(
            status_code=503,
            detail="Agent is not initialized",
        )

    prompt = f"""
    Investigate a potential incident involving service:
    {request.service}

    Call only run_deterministic_investigation for the last
    {request.window_minutes} minutes.

    The tool returns compact deterministic evidence. Do not request raw logs,
    raw traces, or raw metrics. Summarize only the supplied evidence into a
    compact JSON object with: summary, suspected_service,
    failure_mechanism, root_cause_status, impact,
    supporting_evidence_ids, missing_evidence, and next_actions.

    Do not copy metrics or confidence scores into the JSON. Do not invent
    evidence, trace IDs, log IDs, or error messages. If evidence is insufficient,
    mark root_cause_status as undetermined and explain missing evidence.
    """

    try:
        result = await agent.ainvoke({
            "messages": [
                {"role": "user", "content": prompt}
            ]
        })

        messages = result.get("messages", [])
        final_message = messages[-1].content if messages else ""

        deterministic = None
        for message in reversed(messages):
            content = getattr(message, "content", None)
            candidates = []

            if isinstance(content, dict):
                candidates.append(content)
            elif isinstance(content, str):
                candidates.append(content)
            elif isinstance(content, list):
                for block in content:
                    if isinstance(block, dict):
                        text = block.get("text")
                    else:
                        text = getattr(block, "text", None)
                    if isinstance(text, str):
                        candidates.append(text)

            for candidate_text in candidates:
                if isinstance(candidate_text, dict):
                    candidate = candidate_text
                else:
                    try:
                        candidate = json.loads(candidate_text)
                    except (json.JSONDecodeError, TypeError):
                        continue

                if isinstance(candidate, dict) and "rca" in candidate:
                    deterministic = candidate
                    break

            if deterministic is not None:
                break

        if deterministic is None:
            raise HTTPException(
                status_code=502,
                detail="Deterministic investigation did not complete successfully",
            )

        return {
            "service": request.service,
            "window_minutes": request.window_minutes,
            "report": final_message,
            "deterministic": deterministic,
            "rca": deterministic.get("rca"),
            "hypotheses": (
                deterministic.get("ranked_hypotheses", [])
                or deterministic.get("llm_evidence", {}).get("hypotheses", [])
            ),
            "confidence": deterministic.get("rca", {}).get("confidence"),
            "limitations": deterministic.get("rca", {}).get("limitations", []),
        }

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Investigation failed: {str(exc)}",
        )
