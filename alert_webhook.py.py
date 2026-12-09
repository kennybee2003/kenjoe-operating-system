async def process_and_broadcast_alerts(
    payload: AlertmanagerWebhookPayload,
    redis_publisher: Any = None,
):
    """Logs each alert to SQLite audit storage and notifies the admin HUD via Redis."""
    loop = asyncio.get_running_loop()

    for alert in payload.alerts:
        # Offload blocking SQLite write to default thread executor
        audit_entry = await loop.run_in_executor(
            None, _write_audit_record, alert, payload.receiver
        )

        # Optionally broadcast live alert banner to KenJoe OS Admin HUD
        if redis_publisher and getattr(redis_publisher, "redis_client", None):
            hud_event = {
                "event_category": "SYSTEM_ALERT",
                "receiver": payload.receiver,
                "alert": audit_entry,
            }
            await redis_publisher.redis_client.publish(
                "kenjoe:telemetry:admin", json.dumps(hud_event)
            )


@router.post("/webhook", status_code=status.HTTP_200_OK)
async def receive_alertmanager_webhook(
    payload: AlertmanagerWebhookPayload,
    background_tasks: BackgroundTasks,
):
    """Receives Alertmanager JSON notifications and queues audit logging."""
    if not payload.alerts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Webhook payload contained zero alert items.",
        )

    # Import global publisher lazily to avoid circular imports
    from main import redis_publisher

    background_tasks.add_task(process_and_broadcast_alerts, payload, redis_publisher)

    return {
        "status": "accepted",
        "group_key": payload.groupKey,
        "alerts_queued": len(payload.alerts),
    }


@router.get("/audit-log", status_code=status.HTTP_200_OK)
async def fetch_recent_audit_logs(limit: int = 25):
    """Retrieves the most recent logged alerts for the KenJoe OS Admin HUD."""
    with sqlite3.connect(AUDIT_DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.execute(
            """
            SELECT id, recorded_at_utc, fingerprint, alert_name, severity,
                   service, status, summary, description, entry_sha256
            FROM alert_audit_ledger
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        )
        rows = [dict(row) for row in cursor.fetchall()]

    return {"count": len(rows), "entries": rows}