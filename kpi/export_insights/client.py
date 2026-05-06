"""
Insights client interface and mock implementation.

The real Anthropic-backed client lands in Phase 4. Until then,
MockInsightsClient lets the entire export pipeline (Celery task, renderers,
storage, status polling, frontend) run end-to-end against a deterministic
canned payload.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class InsightsPayload:
    summary: str
    themes: list[dict[str, Any]] = field(default_factory=list)
    anomalies: list[dict[str, Any]] = field(default_factory=list)
    recommendations: list[dict[str, Any]] = field(default_factory=list)
    truncated_for_token_budget: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            'summary': self.summary,
            'themes': self.themes,
            'anomalies': self.anomalies,
            'recommendations': self.recommendations,
            'truncated_for_token_budget': self.truncated_for_token_budget,
        }


class InsightsClient(ABC):
    @abstractmethod
    def generate(self, payload: dict[str, Any]) -> InsightsPayload:
        """Run insight generation for a prepared payload."""


class MockInsightsClient(InsightsClient):
    """Deterministic placeholder used in Phase 2 and tests."""

    def generate(self, payload: dict[str, Any]) -> InsightsPayload:
        asset_label = payload.get('asset', {}).get('name', 'this dataset')
        submission_count = payload.get('aggregates', {}).get('submission_count', 0)
        return InsightsPayload(
            summary=(
                f'[mock] Cross-submission insights for {asset_label}. '
                f'{submission_count} submissions analyzed. Real synthesis '
                f'lands once the Anthropic client is wired up (Phase 4).'
            ),
            themes=[
                {
                    'name': '[mock] Theme A',
                    'count': 0,
                    'exemplar': 'Replaced by real LLM output.',
                },
            ],
            anomalies=[
                {
                    'field': '[mock] field_name',
                    'value': 'placeholder',
                    'why': 'Mock anomaly; real detection lands in Phase 4.',
                },
            ],
            recommendations=[
                {
                    'priority': 'low',
                    'text': '[mock] Recommendation placeholder.',
                },
            ],
        )
