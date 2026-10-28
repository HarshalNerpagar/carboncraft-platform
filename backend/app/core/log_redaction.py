"""Keep provider access tokens out of logs.

httpx logs every request URL at INFO, and some Graph API calls (Instagram-Login
GETs, the token refresh) must carry access_token in the query string. This filter
rewrites the value before any handler formats the record. Idempotent.
"""
import logging
import re

_TOKEN_RE = re.compile(r"(access_token=)[^&\s\"']+")
_LOGGERS = ("httpx", "httpcore")


class AccessTokenFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        if "access_token=" in message:
            record.msg, record.args = _TOKEN_RE.sub(r"\1REDACTED", message), ()
        return True


def install() -> None:
    for name in _LOGGERS:
        logger = logging.getLogger(name)
        if not any(isinstance(f, AccessTokenFilter) for f in logger.filters):
            logger.addFilter(AccessTokenFilter())
