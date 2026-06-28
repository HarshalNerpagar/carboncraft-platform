"""
CarbonCraft AI System - Print Job Schemas

Pydantic models for office label printing: agent-facing enqueue/status and the
bridge-facing poll/ack/heartbeat contract.
"""

from datetime import datetime
from typing import List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.print_job import PrintJobStatus


# ============ Agent-facing ============

class PrintJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    shipment_id: UUID
    status: PrintJobStatus
    printer_name: Optional[str] = None
    attempts: int = 0
    last_error: Optional[str] = None
    created_at: datetime
    claimed_at: Optional[datetime] = None
    printed_at: Optional[datetime] = None


class PrintJobListResponse(BaseModel):
    jobs: List[PrintJobResponse]


class PrintBatchRequest(BaseModel):
    shipment_ids: List[UUID] = Field(..., min_length=1, max_length=100)


class PrintBatchResponse(BaseModel):
    created: List[PrintJobResponse]
    errors: List[dict]  # [{shipment_id, detail}]


class PrinterStatusResponse(BaseModel):
    online: bool
    printer_name: Optional[str] = None
    last_seen: Optional[datetime] = None


# ============ Bridge-facing ============

class BridgePollResponse(BaseModel):
    job: Optional[PrintJobResponse] = None  # null when the queue is empty (HTTP 200 either way)


class BridgeAckRequest(BaseModel):
    status: Literal["printing", "printed", "failed"]
    printer_name: Optional[str] = None
    error: Optional[str] = None


class BridgeHeartbeatRequest(BaseModel):
    printer_name: Optional[str] = None
    bridge_id: Optional[str] = None
