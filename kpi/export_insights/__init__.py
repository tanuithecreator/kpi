"""
AI insights export module.

Generates cross-submission narrative insights, recommendations, and anomaly
reports as XLSX + PPTX bundles, on top of formpack's standard exports.

Phase 2 (this scaffold): backbone with MockInsightsClient.
Phase 4: real Anthropic integration via AnthropicInsightsClient.
"""

from kpi.export_insights.client import (
    InsightsClient,
    InsightsPayload,
    MockInsightsClient,
)

EXPORT_TYPE_AI_INSIGHTS = 'ai_insights'

__all__ = [
    'EXPORT_TYPE_AI_INSIGHTS',
    'InsightsClient',
    'InsightsPayload',
    'MockInsightsClient',
]
