"""Error logging model for Teacher AI operations."""
import uuid
from datetime import datetime
from sqlalchemy import Column, String, Text, Boolean, DateTime, JSON
from sqlalchemy.dialects.postgresql import UUID
from app.core.database import Base


class ErrorLog(Base):
    """Detailed error logs for debugging and monitoring."""

    __tablename__ = "error_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(UUID(as_uuid=True), nullable=True, index=True)

    # Error classification
    operation = Column(String(100), nullable=False, index=True)  # "analyze_conversation", "extract_patterns"
    error_type = Column(String(100), nullable=False, index=True)  # "AnalysisTimeoutError"
    error_code = Column(String(50), nullable=True, index=True)   # "ANALYSIS_TIMEOUT"

    # Error details
    error_message = Column(Text, nullable=False)
    error_traceback = Column(Text, nullable=True)
    retry_able = Column(Boolean, default=False, index=True)

    # Context
    correlation_id = Column(String(100), nullable=True, index=True)  # For tracking related ops
    context_data = Column(JSON, nullable=True)  # Additional debugging context

    # Timestamps
    occurred_at = Column(DateTime, nullable=False, default=datetime.utcnow, index=True)
