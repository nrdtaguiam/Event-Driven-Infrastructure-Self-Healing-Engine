#!/usr/bin/env python3
import sys
import os
import uuid
from typing import Optional
from fastapi import FastAPI, BackgroundTasks, HTTPException
from pydantic import BaseModel

# Add current directory to path to ensure remediator imports correctly
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
import remediator

app = FastAPI(
    title="Event-Driven Self-Healing Network Engine API",
    description="Collects network syslog/webhook notifications and triggers remediation scripts.",
    version="1.0.0"
)

class AlertPayload(BaseModel):
    alert_id: Optional[str] = None
    event_type: str        # e.g., OSPF_NBR_DOWN, MTU_MISMATCH, CONFIG_DRIFT
    severity: str          # e.g., CRITICAL, WARNING, INFO
    source_device: str     # e.g., r1, r2, r3
    interface: str         # e.g., eth0
    description: Optional[str] = None

@app.post("/api/v1/alerts", status_code=202)
async def collect_alerts(alert: AlertPayload, background_tasks: BackgroundTasks):
    """
    Asynchronous Webhook Endpoint.
    Validates alert payloads and pushes the remediation task to FastAPI's background worker.
    """
    if not alert.alert_id:
        alert.alert_id = str(uuid.uuid4())
        
    print(f"\n{remediator.CYAN}[API Webhook] Incoming alert signature caught:{remediator.RESET}")
    print(f"    - ID: {alert.alert_id}")
    print(f"    - Event: {alert.event_type} ({alert.severity})")
    print(f"    - Device/Interface: {alert.source_device} / {alert.interface}")
    print(f"    - Context: {alert.description}")

    # Dispatch to background task runner so endpoint returns immediately
    background_tasks.add_task(
        remediator.trigger_remediation,
        alert.event_type,
        alert.source_device,
        alert.interface
    )

    return {
        "status": "accepted",
        "alert_id": alert.alert_id,
        "message": f"Remediation playbook for '{alert.event_type}' scheduled successfully."
    }

if __name__ == "__main__":
    import uvicorn
    # Check dependencies before starting
    try:
        import pydantic
    except ImportError:
        print("[*] Installing Pydantic and Uvicorn libraries...")
        import subprocess
        subprocess.run([sys.executable, "-m", "pip", "install", "uvicorn", "pydantic", "fastapi"])
        
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=False)
