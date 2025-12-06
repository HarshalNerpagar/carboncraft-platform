"""
CarbonCraft AI System - Middleware

Custom middleware for request processing.
"""

from app.middleware.api_key import APIKeyMiddleware

__all__ = ["APIKeyMiddleware"]
