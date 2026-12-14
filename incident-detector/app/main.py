
import asyncio
import logging
import math
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Query
from app.correlator import IncidentCorrelator
from app.detector import IncidentDetector
from app.incident_manager import IncidentManager, InvestigationOrchestrator
from app.rules import (
    AGENT_URL,
    DETECTION_INTERVAL_SECONDS,
    DETECTION_WINDOW,
    INCIDENT_DB_PATH,
    INVESTIGATION_COOLDOWN_SECONDS,
    INVESTIGATION_RETRY_MAX_SECONDS,
)

logger = logging.getLogger(__name__)

detector = IncidentDetector()
correlator = IncidentCorrelator()
incident_manager = IncidentManager(
    INCIDENT_DB_PATH,
    INVESTIGATION_COOLDOWN_SECONDS,
    INVESTIGATION_RETRY_MAX_SECONDS,
)
orchestrator = InvestigationOrchestrator(
    incident_manager,
    AGENT_URL,
    int(DETECTION_WINDOW.removesuffix("m")),
)
evaluation_lock = threading.Lock()
latest_service_snapshot = None


def sanitize_for_json(value):
    if isinstance(value, float):
        return value if math.isfinite(value) else None

    if isinstance(value, dict):
        return {
            key: sanitize_for_json(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [sanitize_for_json(item) for item in value]

    return value


def evaluate_incidents():
    """Run one detector evaluation and reconcile the incident lifecycle."""
    global latest_service_snapshot
    with evaluation_lock:
        detection_result = detector.detect()
        latest_service_snapshot = {
            "services": detection_result["services"],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        correlation_result = correlator.correlate(detection_result)
        lifecycle = incident_manager.reconcile(
            correlation_result,
            detection_result["services"],
        )

        return sanitize_for_json({
            **detection_result,
            "correlation": correlation_result,
            "lifecycle": lifecycle,
        })


@asynccontextmanager
async def lifespan(app):
    async def detection_loop():
        while True:
            try:
                await asyncio.to_thread(evaluate_incidents)
            except Exception:
                logger.exception("Automatic incident evaluation failed")
            await asyncio.sleep(DETECTION_INTERVAL_SECONDS)

    task = asyncio.create_task(detection_loop())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(title="Incident Detection Engine", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/services")
def get_services():
    """Return the latest service health snapshot."""
    with evaluation_lock:
        if latest_service_snapshot is None:
            raise HTTPException(
                status_code=503,
                detail="Service health snapshot is not available yet",
            )
        return sanitize_for_json(latest_service_snapshot)


@app.get("/incidents")
def get_incidents(limit: int = Query(default=100, ge=1, le=500)):
    """Return recent incidents from SQLite."""
    try:
        incidents = incident_manager.list_incidents(limit)
        return {
            "count": len(incidents),
            "incidents": incidents,
        }
    except Exception:
        logger.exception("Failed to retrieve incidents")
        raise HTTPException(
            status_code=500,
            detail="Failed to retrieve incidents",
        )


@app.get("/incidents/{incident_id}")
def get_incident(incident_id: int):
    """Return detailed information for one incident."""
    try:
        incident = incident_manager.get_incident(incident_id)
        if incident is None:
            raise HTTPException(
                status_code=404,
                detail="Incident not found",
            )
        return incident
    except HTTPException:
        raise
    except Exception:
        logger.exception("Failed to retrieve incident %s", incident_id)
        raise HTTPException(
            status_code=500,
            detail="Failed to retrieve incident",
        )


@app.post("/incidents/{incident_id}/investigate")
def investigate_incident(incident_id: int):
    """Manually trigger RCA for an eligible incident."""
    incident = incident_manager.get_incident(incident_id)
    if incident is None:
        raise HTTPException(
            status_code=404,
            detail="Incident not found",
        )
    if incident["status"] == "investigating":
        raise HTTPException(
            status_code=409,
            detail="Investigation is already running",
        )
    if incident["status"] == "resolved":
        raise HTTPException(
            status_code=409,
            detail="Cannot investigate a resolved incident",
        )
    result = orchestrator.investigate(incident)
    if result["status"] == "already_running_or_not_eligible":
        raise HTTPException(
            status_code=409,
            detail="Incident is no longer eligible for investigation",
        )
    if result["status"] == "retry_scheduled":
        raise HTTPException(
            status_code=502,
            detail=result,
        )
    return result


@app.get("/detect")
def detect_incidents():
    try:
        return evaluate_incidents()

    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Incident detection failed: {str(exc)}",
        )
