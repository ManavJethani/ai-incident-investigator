"""Application entry point for the incident investigator."""
from fastapi import FastAPI, HTTPException

from app.models import InvestigationRequest
from app.services.investigation import investigate

app = FastAPI(
    title="AI Incident Investigator",
    description="Telemetry investigation and evidence correlation API",
    version="0.1.0",
)


@app.get("/health")
async def health():

    return {
        "service": "incident-investigator",
        "status": "healthy",
    }


@app.post("/investigate")
async def run_investigation(
    request: InvestigationRequest
):

    try:

        return await investigate(
            request.service,
            request.window_minutes,
        )

    except Exception as exc:

        raise HTTPException(
            status_code=500,
            detail=f"Investigation failed: {str(exc)}",
        )