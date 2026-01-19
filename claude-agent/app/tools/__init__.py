# Read-only database tools for Claude Agent

from .read_orders import get_orders_tool
from .read_products import get_products_tool
from .read_customer import get_customer_profile_tool

# List of all tools for MCP server
ALL_TOOLS = [
    get_orders_tool,
    get_products_tool,
    get_customer_profile_tool,
]

__all__ = [
    "get_orders_tool",
    "get_products_tool",
    "get_customer_profile_tool",
    "ALL_TOOLS",
]
