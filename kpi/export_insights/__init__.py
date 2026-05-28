"""
AI insights export module.

Generates cross-submission narrative insights, recommendations, and anomaly
reports as XLSX + PPTX bundles, on top of formpack's standard exports.

Phase 2 (this scaffold): backbone with MockInsightsClient.
Phase 4: real Anthropic integration via AnthropicInsightsClient.
"""

from kpi.export_insights.client import (
    AnthropicInsightsClient,
    InsightsClient,
    InsightsClientError,
    InsightsPayload,
    MockInsightsClient,
    build_client_from_settings,
)

EXPORT_TYPE_AI_INSIGHTS = 'ai_insights'

__all__ = [
    'AnthropicInsightsClient',
    'EXPORT_TYPE_AI_INSIGHTS',
    'InsightsClient',
    'InsightsClientError',
    'InsightsPayload',
    'MockInsightsClient',
    'build_client_from_settings',
]
