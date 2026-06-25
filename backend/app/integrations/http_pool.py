"""
Shared pooled httpx client for outbound integration calls.

Replaces per-call ``httpx.AsyncClient(...)`` (a fresh TCP + TLS handshake on every
request) with ONE process-local pooled client (keepalive + connection reuse).

Call sites keep their exact shape — ``async with pooled_client(timeout=X) as client:``
then ``client.get(...)`` / ``client.post(...)`` — but the yielded proxy injects the
per-call timeout (and follow_redirects) into each request and does NOT close the
shared client on exit. The client is created lazily and closed on app/worker shutdown.
"""

from contextlib import asynccontextmanager
from typing import Optional

import httpx

_client: Optional[httpx.AsyncClient] = None


def _shared() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0),
            limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
        )
    return _client


class _ClientProxy:
    """Forwards get/post to the shared client, injecting per-call timeout/redirects."""

    def __init__(self, client: httpx.AsyncClient, timeout: float, follow_redirects: bool):
        self._client = client
        self._timeout = timeout
        self._follow_redirects = follow_redirects

    async def get(self, *args, **kwargs):
        kwargs.setdefault("timeout", self._timeout)
        kwargs.setdefault("follow_redirects", self._follow_redirects)
        return await self._client.get(*args, **kwargs)

    async def post(self, *args, **kwargs):
        kwargs.setdefault("timeout", self._timeout)
        kwargs.setdefault("follow_redirects", self._follow_redirects)
        return await self._client.post(*args, **kwargs)

    def __getattr__(self, name):
        # Fallback for any other client attribute/method (none used today).
        return getattr(self._client, name)


@asynccontextmanager
async def pooled_client(timeout: float = 30.0, follow_redirects: bool = False):
    """Drop-in replacement for ``httpx.AsyncClient(timeout=...)`` that pools connections."""
    yield _ClientProxy(_shared(), timeout, follow_redirects)
    # Intentionally does NOT close the shared client on exit.


async def close_http_pool() -> None:
    global _client
    if _client is not None and not _client.is_closed:
        try:
            await _client.aclose()
        except Exception:
            pass
    _client = None
