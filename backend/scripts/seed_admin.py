#!/usr/bin/env python3
"""
CarbonCraft AI System - Seed Admin User Script

Creates the initial admin user for the system.
Usage: python scripts/seed_admin.py
"""

import asyncio
import sys
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import select
from app.core.database import async_session_maker
from app.models import Agent, AgentRole
from app.services.auth_service import auth_service


async def seed_admin():
    """Create the initial admin user if it doesn't exist."""
    async with async_session_maker() as db:
        # Check if admin already exists
        result = await db.execute(
            select(Agent).where(Agent.email == "admin@carboncraft.in")
        )
        existing = result.scalar_one_or_none()

        if existing:
            print("Admin user already exists!")
            print(f"  Email: {existing.email}")
            print(f"  Name: {existing.name}")
            print(f"  Role: {existing.role.value}")
            return

        # Create admin user
        admin = await auth_service.register_agent(
            db=db,
            email="admin@carboncraft.in",
            password="admin123",
            name="Admin User",
            role=AgentRole.ADMIN,
            phone=None,
        )

        print("Admin user created successfully!")
        print(f"  Email: {admin.email}")
        print(f"  Password: admin123")
        print(f"  Name: {admin.name}")
        print(f"  Role: {admin.role.value}")
        print("\n⚠️  Please change the password after first login!")


if __name__ == "__main__":
    asyncio.run(seed_admin())
