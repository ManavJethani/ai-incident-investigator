"""SQLite-backed incident lifecycle and investigation orchestration."""

import hashlib
import json
import os
import sqlite3
import threading
from datetime import datetime, timedelta, timezone

import requests


ACTIVE_STATUSES = ("detected", "investigating", "investigated")


def utc_now():
    return datetime.now(timezone.utc)


def isoformat(value):
    return value.isoformat()


class IncidentManager:
    """Persist incidents and transition them through their lifecycle."""

    def __init__(self, db_path, cooldown_seconds, retry_max_seconds):
        self.db_path = db_path
        self.cooldown_seconds = cooldown_seconds
        self.retry_max_seconds = retry_max_seconds
        self._lock = threading.Lock()

        os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
        self._initialize()

    def _connect(self):
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self):
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS incidents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fingerprint TEXT NOT NULL,
                    service TEXT NOT NULL,
                    status TEXT NOT NULL,
                    healthy_streak INTEGER NOT NULL DEFAULT 0,
                    investigation_attempts INTEGER NOT NULL DEFAULT 0,
                    next_retry_at TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    resolved_at TEXT,
                    evidence_json TEXT NOT NULL,
                    investigation_report TEXT,
                    last_error TEXT
                );

                CREATE UNIQUE INDEX IF NOT EXISTS active_incident_fingerprint
                ON incidents(fingerprint)
                WHERE status IN ('detected', 'investigating', 'investigated');
                """
            )

        with self._connect() as connection:
            columns = {
                row["name"]
                for row in connection.execute(
                    "PRAGMA table_info(incidents)"
                ).fetchall()
            }
            if "investigation_json" not in columns:
                connection.execute(
                    "ALTER TABLE incidents ADD COLUMN investigation_json TEXT"
                )

    @staticmethod
    def _serialize_incident(row):
        incident = dict(row)
        try:
            incident["evidence"] = json.loads(
                incident.pop("evidence_json")
            )
        except (TypeError, json.JSONDecodeError):
            incident["evidence"] = {}

        raw_investigation = incident.pop("investigation_json", None)
        try:
            incident["investigation"] = (
                json.loads(raw_investigation)
                if raw_investigation else None
            )
        except (TypeError, json.JSONDecodeError):
            incident["investigation"] = None
        return incident

    def list_incidents(self, limit=100):
        """Return recent incidents, including resolved incidents."""
        limit = max(1, min(int(limit), 500))
        with self._lock, self._connect() as connection:
            rows = connection.execute(
                """
                SELECT *
                FROM incidents
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [self._serialize_incident(row) for row in rows]

    def get_incident(self, incident_id):
        """Return one incident by ID."""
        with self._lock, self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM incidents WHERE id = ?",
                (incident_id,),
            ).fetchone()
        return self._serialize_incident(row) if row else None

    @staticmethod
    def fingerprint(service):
        return hashlib.sha256(service.encode()).hexdigest()

    def reconcile(self, correlation_result, service_status):
        """Create, deduplicate, and recover incidents from one evaluation."""
        now = utc_now()
        status_by_service = {
            item["service"]: item.get("status")
            for item in service_status
        }
        candidates = {
            incident["suspected_root_cause"]: incident
            for incident in correlation_result.get("incidents", [])
            if incident.get("suspected_root_cause")
        }
        created = []
        retryable = []
        resolved = []

        with self._lock, self._connect() as connection:
            active_rows = connection.execute(
                "SELECT * FROM incidents WHERE status IN ('detected', 'investigating', 'investigated')"
            ).fetchall()
            active_by_fingerprint = {
                row["fingerprint"]: row for row in active_rows
            }

            for service, evidence in candidates.items():
                fingerprint = self.fingerprint(service)
                existing = active_by_fingerprint.get(fingerprint)
                evidence_json = json.dumps(evidence, sort_keys=True)

                if existing is None:
                    cursor = connection.execute(
                        """
                        INSERT INTO incidents (
                            fingerprint, service, status, created_at, updated_at,
                            evidence_json
                        ) VALUES (?, ?, 'detected', ?, ?, ?)
                        """,
                        (
                            fingerprint,
                            service,
                            isoformat(now),
                            isoformat(now),
                            evidence_json,
                        ),
                    )
                    created.append({"id": cursor.lastrowid, "service": service})
                else:
                    connection.execute(
                        """
                        UPDATE incidents
                        SET healthy_streak = 0, updated_at = ?, evidence_json = ?
                        WHERE id = ?
                        """,
                        (isoformat(now), evidence_json, existing["id"]),
                    )
                    if (
                        existing["status"] == "detected"
                        and existing["next_retry_at"]
                        and datetime.fromisoformat(existing["next_retry_at"]) <= now
                    ):
                        retryable.append({"id": existing["id"], "service": service})

            for row in active_rows:
                if row["fingerprint"] in {
                    self.fingerprint(service) for service in candidates
                }:
                    continue

                # Only two consecutive *healthy* evaluations resolve an
                # incident. Unknown telemetry must not close it.
                if status_by_service.get(row["service"]) != "healthy":
                    continue

                healthy_streak = row["healthy_streak"] + 1
                if healthy_streak >= 2:
                    connection.execute(
                        """
                        UPDATE incidents
                        SET status = 'resolved', healthy_streak = ?,
                            resolved_at = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            healthy_streak,
                            isoformat(now),
                            isoformat(now),
                            row["id"],
                        ),
                    )
                    resolved.append({"id": row["id"], "service": row["service"]})
                else:
                    connection.execute(
                        "UPDATE incidents SET healthy_streak = ?, updated_at = ? WHERE id = ?",
                        (healthy_streak, isoformat(now), row["id"]),
                    )

        return {"created": created, "retryable": retryable, "resolved": resolved}

    def start_investigation(self, incident_id):
        """Atomically claim an incident for manual investigation."""
        with self._lock, self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE incidents
                SET status = 'investigating', next_retry_at = NULL,
                    updated_at = ?
                WHERE id = ?
                  AND status IN ('detected', 'investigated')
                """,
                (isoformat(utc_now()), incident_id),
            )
            return cursor.rowcount == 1

    def complete_investigation(self, incident_id, payload):
        """Persist the full structured investigation result."""
        investigation_json = json.dumps(payload, default=str)
        report = payload.get("report", "")
        with self._lock, self._connect() as connection:
            connection.execute(
                """
                UPDATE incidents
                SET status = 'investigated',
                    investigation_report = ?,
                    investigation_json = ?,
                    last_error = NULL,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    str(report),
                    investigation_json,
                    isoformat(utc_now()),
                    incident_id,
                ),
            )

    def fail_investigation(self, incident_id, error):
        now = utc_now()
        with self._lock, self._connect() as connection:
            row = connection.execute(
                "SELECT investigation_attempts FROM incidents WHERE id = ?",
                (incident_id,),
            ).fetchone()
            attempts = (row["investigation_attempts"] if row else 0) + 1
            delay = min(
                self.cooldown_seconds * (2 ** (attempts - 1)),
                self.retry_max_seconds,
            )
            next_retry = now + timedelta(seconds=delay)
            connection.execute(
                """
                UPDATE incidents
                SET status = 'detected', investigation_attempts = ?,
                    next_retry_at = ?, last_error = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    attempts,
                    isoformat(next_retry),
                    error,
                    isoformat(now),
                    incident_id,
                ),
            )
        return delay


class InvestigationOrchestrator:
    """Trigger the existing LangGraph agent for eligible incident events."""

    def __init__(self, manager, agent_url, window_minutes):
        self.manager = manager
        self.agent_url = agent_url.rstrip("/")
        self.window_minutes = window_minutes
        self.session = requests.Session()

    def investigate(self, incident):
        incident_id = incident["id"]
        if not self.manager.start_investigation(incident_id):
            return {
                "incident_id": incident_id,
                "service": incident["service"],
                "status": "already_running_or_not_eligible",
            }
        try:
            response = self.session.post(
                f"{self.agent_url}/investigate",
                json={
                    "service": incident["service"],
                    "window_minutes": self.window_minutes,
                },
                timeout=180,
            )
            response.raise_for_status()
            payload = response.json()
            self.manager.complete_investigation(
                incident_id,
                payload,
            )
            return {
                "incident_id": incident_id,
                "service": incident["service"],
                "status": "investigated",
            }
        except (requests.RequestException, ValueError) as exc:
            retry_in_seconds = self.manager.fail_investigation(
                incident_id,
                str(exc),
            )
            return {
                "incident_id": incident_id,
                "service": incident["service"],
                "status": "retry_scheduled",
                "retry_in_seconds": retry_in_seconds,
            }
