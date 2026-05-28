"""
Verst fork: log scrubbing.

Redacts values whose key matches secret/PII patterns from log records and
Sentry event payloads. Added in Phase 6 to keep AI keys, auth tokens, and
raw submission data out of logs and crash reports.
"""

from __future__ import annotations

import logging
import re
from typing import Any

# Match keys whose name suggests a secret or raw user data. Tuned to be
# conservative — false positives just produce `[REDACTED]` in a log line.
_SENSITIVE_KEY_PATTERN = re.compile(
    r'(api[_-]?key|secret|password|token|authorization|cookie|submission_)',
    re.IGNORECASE,
)

_REDACTED = '[REDACTED]'


def _scrub(value: Any, depth: int = 0) -> Any:
    if depth > 8:
        return value
    if isinstance(value, dict):
        return {
            k: (_REDACTED if isinstance(k, str) and _SENSITIVE_KEY_PATTERN.search(k) else _scrub(v, depth + 1))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        scrubbed = [_scrub(v, depth + 1) for v in value]
        return type(value)(scrubbed) if isinstance(value, tuple) else scrubbed
    return value


class SensitiveDataFilter(logging.Filter):
    """Scrub sensitive keys from `record.args` and any dict-valued extras."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, dict):
            record.args = _scrub(record.args)
        elif isinstance(record.args, tuple):
            record.args = tuple(_scrub(a) for a in record.args)
        # Best-effort scrub of arbitrary attrs added via extra={...}
        for attr in list(record.__dict__):
            if isinstance(attr, str) and _SENSITIVE_KEY_PATTERN.search(attr):
                record.__dict__[attr] = _REDACTED
        return True


def sentry_before_send(event: dict, hint: dict) -> dict:
    """Sentry hook: deep-scrub the event payload before it leaves the process."""
    return _scrub(event)
