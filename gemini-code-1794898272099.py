import asyncio
import hashlib
import json
import logging
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, BackgroundTasks, HTTPException, status
from pydantic import BaseModel, Field

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("KenJoeOS-AlertWebhook")

router = APIRouter(prefix="/api/v1/alerts", tags=["Telemetry Alerts"])

AUDIT_DB_PATH = "kenjoe_audit_ledger.db"


# --- Pydantic Schemas for Prometheus Alertmanager v4 Webhook Payload ---

class AlertItem(BaseModel):
    status: str  # "firing" or "resolved"
    labels: Dict[str, str] = Field(default_factory=dict)
    annotations: Dict[str, str] = Field(default_factory=dict)
    startsAt: str
    endsAt: Optional[str] = None
    generatorURL: Optional[str] = None
    fingerprint: str


class AlertmanagerWebhookPayload(BaseModel):
    version: str = "4"
    groupKey: str
    truncatedAlerts: int = 0
    status: str  # "firing" or "resolved"
    receiver: str
    groupLabels: Dict[str, str] = Field(default_factory=dict)
    commonLabels: Dict[str, str] = Field(default_factory=dict)
    commonAnnotations: Dict[str, str] = Field(default_factory=dict)
    externalURL: str
    alerts: List[AlertItem]


# --- SQLite Audit Storage Helper ---

def init_audit_db():
    """Initializes the immutable-style audit log table in SQLite."""
    with sqlite3.connect(AUDIT_DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS alert_audit_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recorded_at_utc TEXT NOT NULL,
                fingerprint TEXT NOT NULL,
                alert_name TEXT NOT NULL,
                severity TEXT NOT NULL,
                service TEXT NOT NULL,
                status TEXT NOT NULL,
                summary TEXT,
                description TEXT,
                starts_at TEXT NOT NULL,
                ends_at TEXT,
                raw_payload_json TEXT NOT NULL,
                entry_sha256 TEXT NOT NULL
            )
        """)
        conn.commit()


def _write_audit_record(alert: AlertItem, receiver: str):
    """Persists a single alert event with a SHA-256 integrity digest."""
    recorded_at = datetime.now(timezone.utc).isoformat()
    alert_name = alert.labels.get("alertname", "UnknownAlert")
    severity = alert.labels.get("severity", "info")
    service = alert.labels.get("service", "kenjoe-core")
    summary = alert.annotations.get("summary", "")
    description = alert.annotations.get("description", "")
    raw_json = alert.model_dump_json()

    # Compute deterministic SHA-256 digest for audit verification
    digest_material = f"{recorded_at}|{alert.fingerprint}|{alert.status}|{raw_json}".encode("utf-8")
    entry_hash = hashlib.sha256(digest_material).hexdigest()

    with sqlite3.connect(AUDIT_DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO alert_audit_ledger (
                recorded_at_utc, fingerprint, alert_name, severity, service,
                status, summary, description, starts_at, ends_at,
                raw_payload_json, entry_sha256
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                recorded_at,
                alert.fingerprint,
                alert_name,
                severity,
                service,
                alert.status,
                summary,
                description,
                alert.startsAt,
                alert.endsAt,
                raw_json,
                entry_hash,
            ),
        )
        conn.commit()

    logger.info(
        f"[AUDIT LOGGED] Alert={alert_name} | Status={alert.status.upper()} | "
        f"Severity={severity} | Hash={entry_hash[:12]}..."
    )
    return {
        "recorded_at_utc": recorded_at,
        "fingerprint": alert.fingerprint,
        "alert_name": alert_name,
        "severity": severity,
        "service": service,
        "status": alert.status,
        "summary": summary,
        "description": description,
        "entry_sha256": entry_hash,
    }