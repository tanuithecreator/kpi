"""
Payload builder.

Phase 2: returns a stub payload sufficient for the renderers and the mock
client. Phase 3 fleshes this out with real schema slice, aggregate stats
(via kobo.apps.reports.report_data.data_by_identifiers), stratified raw
sampling, PII redaction, and token-budget truncation.
"""

from __future__ import annotations

from typing import Any, Iterable


def build_payload(asset, submission_stream: Iterable[dict] | None = None) -> dict[str, Any]:
    submissions = list(submission_stream) if submission_stream is not None else []
    return {
        'asset': {
            'uid': getattr(asset, 'uid', None),
            'name': getattr(asset, 'name', None),
        },
        'schema': {
            # Phase 3: slice from asset.latest_deployed_version.to_formpack_schema().
            'fields': [],
        },
        'aggregates': {
            'submission_count': len(submissions),
            # Phase 3: per-question frequencies + numeric stats.
        },
        'sample': {
            'rows': [],
            'strategy': 'none',  # Phase 3: 'stratified' | 'random' | 'none'.
        },
    }
