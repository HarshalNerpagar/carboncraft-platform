"""
Internal API Router for inter-service communication.

These endpoints are for internal services like claude-agent and should NOT
be exposed to the public internet. They use API key authentication.
"""

from fastapi import APIRouter

from . import whatsapp

internal_router = APIRouter(tags=["Internal"])

internal_router.include_router(whatsapp.router)
