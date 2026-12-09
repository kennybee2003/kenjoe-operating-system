import sqlite3
from typing import List, Optional
from fastapi import FastAPI, HTTPException, Query, status
from pydantic import BaseModel

app = FastAPI(
    title="KenJoe Multiverse Deposit Ledger API",
    version="1.0.0",
    description="FastAPI backend to query persistent SQLite deposit history and audit logs."
)

DB_FILE = "deposit_monitor.db"

# Pydantic Response Models
class DepositEventResponse(BaseModel):
    id: int
    transaction_id: str
    status: str
    amount: Optional[float]
    currency: Optional[str]
    details: Optional[str]
    timestamp: str

class AuditLogResponse(BaseModel):
    id: int
    level: str
    message: str
    timestamp: str

def get_db_connection():
    """Helper function to establish a row-factory SQLite connection."""
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn

@app.get("/api/v1/deposits/history", response_model=List[DepositEventResponse], status_code=status.HTTP_200_OK)
async def get_deposit_history(
    transaction_id: Optional[str] = Query(None, description="Filter by specific Transaction ID"),
    limit: int = Query(50, ge=1, le=500, description="Maximum number of records to return")
):
    """
    Query historical deposit events and status changes from the SQLite database.
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        if transaction_id:
            cursor.execute(
                "SELECT * FROM deposit_events WHERE transaction_id = ? ORDER BY timestamp DESC LIMIT ?",
                (transaction_id, limit)
            )
        else:
            cursor.execute(
                "SELECT * FROM deposit_events ORDER BY timestamp DESC LIMIT ?",
                (limit,)
            )
            
        rows = cursor.fetchall()
        conn.close()
        
        return [dict(row) for row in rows]
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Database query failed: {str(e)}"
        )

@app.get("/api/v1/audit/logs", response_model=List[AuditLogResponse], status_code=status.HTTP_200_OK)
async def get_audit_logs(
    level: Optional[str] = Query(None, description="Filter by log level (e.g., INFO, ERROR, WARNING)"),
    limit: int = Query(100, ge=1, le=1000, description="Maximum number of logs to return")
):
    """
    Query system audit logs and runtime telemetry events stored in SQLite.
    """
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        if level:
            cursor.execute(
                "SELECT * FROM audit_logs WHERE level = ? ORDER BY timestamp DESC LIMIT ?",
                (level.upper(), limit)
            )
        else:
            cursor.execute(
                "SELECT * FROM audit_logs ORDER BY timestamp DESC LIMIT ?",
                (limit,)
            )
            
        rows = cursor.fetchall()
        conn.close()
        
        return [dict(row) for row in rows]
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Audit log query failed: {str(e)}"
        )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)