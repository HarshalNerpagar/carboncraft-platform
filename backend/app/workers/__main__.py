"""
CarbonCraft AI System - Workers Package Entry Point

Allows running the training worker with: python -m app.workers

Usage:
    python -m app.workers                  # Run training worker
    python -m app.workers.training_worker  # Run training worker directly
"""

import asyncio

from .training_worker import main

if __name__ == "__main__":
    asyncio.run(main())
