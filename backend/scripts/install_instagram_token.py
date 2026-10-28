"""Install a freshly authorized Instagram-Login token on its channel.

Usage (the token is read from stdin and never printed or logged):
    docker exec -i carboncraft_backend python scripts/install_instagram_token.py <ig_account_id> < token_file

Verifies with Meta that the token belongs to <ig_account_id> before storing it,
then stamps refresh/expiry so the weekly refresh job keeps it alive.
"""
import asyncio
import sys

from app.core.log_redaction import install as install_log_redaction
from app.services.instagram_token_service import install_token


async def main() -> int:
    if len(sys.argv) != 2:
        print("usage: install_instagram_token.py <ig_account_id> < token", file=sys.stderr)
        return 2
    token = sys.stdin.read().strip()
    if not token.startswith("IG") or len(token) < 100 or any(c.isspace() for c in token):
        print("refused: that does not look like an Instagram-Login token", file=sys.stderr)
        return 2
    install_log_redaction()
    result = await install_token(sys.argv[1], token)
    print(f"installed for @{result['username']}; refresh job keeps it alive (nominal expiry {result['expires_at']})")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
