"""
CarbonCraft AI System - Workers Package

Dedicated worker processes for durable background task execution.

Workers in this package:
- training_worker: Processes training conversations with heartbeat monitoring
- batch_processor_worker: Processes batched customer messages for AI response

Run workers with: python -m app.workers.training_worker
"""

from .training_worker import TrainingWorker
from .batch_processor_worker import BatchProcessorWorker, batch_processor_worker

__all__ = ["TrainingWorker", "BatchProcessorWorker", "batch_processor_worker"]
