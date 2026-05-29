"""
Phase 4 Anthropic-client tests.

These never make real network calls — a FakeAnthropicClient is injected via
the `client` constructor kwarg, so we can assert on prompt construction,
parsing, retry behavior, and provenance fields without an API key.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import anthropic
import pytest

from kpi.export_insights.client import (
    INSIGHTS_JSON_SCHEMA,
    AnthropicInsightsClient,
    InsightsClientError,
    InsightsPayload,
)


# ---- Fake SDK shapes -------------------------------------------------------


@dataclass
class _Block:
    type: str
    text: str = ''


@dataclass
class _Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0


@dataclass
class _FakeResponse:
    content: list[_Block]
    usage: _Usage
    model: str = 'claude-sonnet-4-6'


class _FakeMessages:
    def __init__(self, parent: 'FakeAnthropicClient'):
        self._parent = parent

    def create(self, **kwargs):
        self._parent.calls.append(kwargs)
        if self._parent.script:
            outcome = self._parent.script.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        # Default: echo back a valid stub response.
        return _FakeResponse(
            content=[_Block('text', json.dumps(_VALID_PAYLOAD))],
            usage=_Usage(input_tokens=100, output_tokens=200),
        )


class FakeAnthropicClient:
    def __init__(self):
        self.calls: list[dict] = []
        self.script: list[Any] = []
        self.messages = _FakeMessages(self)


# ---- Fixtures --------------------------------------------------------------


_VALID_PAYLOAD = {
    'summary': 'Three-region survey of 240 households shows clear regional gaps.',
    'themes': [
        {
            'name': 'Water access',
            'count': 84,
            'exemplar': 'No tap in the village.',
            'chart_labels': ['North', 'South', 'East'],
            'chart_values': [40, 30, 14],
        }
    ],
    'anomalies': [
        {'field': 'age', 'value': '215', 'why': 'Above plausible cap.'}
    ],
    'recommendations': [
        {'priority': 'high', 'text': 'Deploy mobile water tanks.'}
    ],
}


def _payload_with_schema() -> dict[str, Any]:
    return {
        'asset': {'uid': 'aTEST', 'name': 'Demo'},
        'schema': {
            'fields': [
                {'name': 'region', 'type': 'select_one', 'select_from': 'regions'},
                {'name': 'age', 'type': 'integer'},
            ],
            'choices': {'regions': [{'name': 'north'}, {'name': 'south'}]},
        },
        'aggregates': {'submission_count': 240, 'per_question': {}},
        'sample': {'rows': [], 'strategy': 'none'},
        'truncated_for_token_budget': False,
    }


# ---- Tests -----------------------------------------------------------------


def test_anthropic_client_requires_api_key(monkeypatch):
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    with pytest.raises(InsightsClientError, match='API key not configured'):
        AnthropicInsightsClient()


def test_anthropic_client_accepts_injected_client_without_key():
    fake = FakeAnthropicClient()
    # Injecting client bypasses key lookup — useful for tests + offline dev.
    AnthropicInsightsClient(client=fake)


def test_generate_builds_cache_friendly_system_blocks():
    fake = FakeAnthropicClient()
    AnthropicInsightsClient(client=fake).generate(_payload_with_schema())

    assert len(fake.calls) == 1
    call = fake.calls[0]
    system = call['system']
    assert isinstance(system, list)
    assert len(system) == 2
    assert system[0]['type'] == 'text'
    assert 'Verst Forms' in system[0]['text']
    assert 'cache_control' not in system[0]  # static instructions block
    # Schema block is the cached one — same prefix → same cache key.
    assert system[1]['cache_control'] == {'type': 'ephemeral'}
    assert 'Form schema' in system[1]['text']
    assert 'region' in system[1]['text']  # schema field present


def test_generate_uses_adaptive_thinking_and_structured_output():
    fake = FakeAnthropicClient()
    AnthropicInsightsClient(client=fake).generate(_payload_with_schema())

    call = fake.calls[0]
    assert call['thinking'] == {'type': 'adaptive'}
    assert call['output_config']['effort'] == 'high'
    assert call['output_config']['format']['type'] == 'json_schema'
    assert call['output_config']['format']['schema'] is INSIGHTS_JSON_SCHEMA


def test_generate_uses_default_model_and_max_tokens():
    fake = FakeAnthropicClient()
    AnthropicInsightsClient(client=fake).generate(_payload_with_schema())

    call = fake.calls[0]
    assert call['model'] == 'claude-sonnet-4-6'
    assert call['max_tokens'] == AnthropicInsightsClient.DEFAULT_MAX_TOKENS


def test_generate_respects_constructor_overrides():
    fake = FakeAnthropicClient()
    AnthropicInsightsClient(
        client=fake, model='claude-sonnet-4-6', max_tokens=2048
    ).generate(_payload_with_schema())

    call = fake.calls[0]
    assert call['model'] == 'claude-sonnet-4-6'
    assert call['max_tokens'] == 2048


def test_generate_volatile_content_excludes_schema():
    fake = FakeAnthropicClient()
    AnthropicInsightsClient(client=fake).generate(_payload_with_schema())

    user_text = fake.calls[0]['messages'][0]['content']
    assert 'aggregates' in user_text
    assert 'sample' in user_text
    # Schema must NOT appear in the user turn — it's in the cached system.
    assert 'select_from' not in user_text


def test_generate_parses_structured_response():
    fake = FakeAnthropicClient()
    result = AnthropicInsightsClient(client=fake).generate(_payload_with_schema())

    assert isinstance(result, InsightsPayload)
    assert result.summary.startswith('Three-region survey')
    assert result.themes[0]['name'] == 'Water access'
    assert result.anomalies[0]['field'] == 'age'
    assert result.recommendations[0]['priority'] == 'high'


def test_generate_propagates_truncation_flag_from_payload():
    fake = FakeAnthropicClient()
    payload = _payload_with_schema()
    payload['truncated_for_token_budget'] = True
    result = AnthropicInsightsClient(client=fake).generate(payload)
    assert result.truncated_for_token_budget is True


def test_generate_records_provenance_from_usage():
    fake = FakeAnthropicClient()
    fake.script = [
        _FakeResponse(
            content=[_Block('text', json.dumps(_VALID_PAYLOAD))],
            usage=_Usage(
                input_tokens=1234,
                output_tokens=567,
                cache_read_input_tokens=900,
                cache_creation_input_tokens=0,
            ),
            model='claude-sonnet-4-6',
        )
    ]
    result = AnthropicInsightsClient(client=fake).generate(_payload_with_schema())
    assert result.model == 'claude-sonnet-4-6'
    assert result.input_tokens == 1234
    assert result.output_tokens == 567
    assert result.cache_read_input_tokens == 900
    assert result.cache_creation_input_tokens == 0


def test_generate_raises_when_response_has_no_text_block():
    fake = FakeAnthropicClient()
    fake.script = [_FakeResponse(content=[], usage=_Usage())]
    with pytest.raises(InsightsClientError, match='no text block'):
        AnthropicInsightsClient(client=fake).generate(_payload_with_schema())


def test_generate_raises_on_invalid_json():
    fake = FakeAnthropicClient()
    fake.script = [
        _FakeResponse(content=[_Block('text', 'not-json{')], usage=_Usage())
    ]
    with pytest.raises(InsightsClientError, match='not valid JSON'):
        AnthropicInsightsClient(client=fake).generate(_payload_with_schema())


def _make_rate_limit_error() -> anthropic.RateLimitError:
    """Construct a real RateLimitError with a stubbed httpx response."""
    import httpx

    request = httpx.Request('POST', 'https://api.anthropic.com/v1/messages')
    response = httpx.Response(429, request=request)
    return anthropic.RateLimitError(
        message='rate limited', response=response, body=None
    )


def test_generate_retries_on_rate_limit_then_succeeds(monkeypatch):
    monkeypatch.setattr('time.sleep', lambda *_: None)  # don't actually wait
    fake = FakeAnthropicClient()
    fake.script = [
        _make_rate_limit_error(),
        _make_rate_limit_error(),
        _FakeResponse(
            content=[_Block('text', json.dumps(_VALID_PAYLOAD))],
            usage=_Usage(input_tokens=10, output_tokens=20),
        ),
    ]
    result = AnthropicInsightsClient(
        client=fake, max_retries=3
    ).generate(_payload_with_schema())
    assert len(fake.calls) == 3
    assert result.summary.startswith('Three-region survey')


def test_generate_gives_up_after_max_retries(monkeypatch):
    monkeypatch.setattr('time.sleep', lambda *_: None)
    fake = FakeAnthropicClient()
    fake.script = [_make_rate_limit_error() for _ in range(5)]
    with pytest.raises(InsightsClientError, match='after 3 attempts'):
        AnthropicInsightsClient(
            client=fake, max_retries=3
        ).generate(_payload_with_schema())
    assert len(fake.calls) == 3


def test_resolve_api_key_prefers_constance_override(monkeypatch):
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'from-env')
    monkeypatch.setattr(
        AnthropicInsightsClient, '_resolve_setting',
        staticmethod(lambda name: 'from-constance' if name == 'ANTHROPIC_API_KEY_OVERRIDE' else ''),
    )
    assert AnthropicInsightsClient._resolve_api_key() == 'from-constance'


def test_resolve_api_key_falls_back_to_env(monkeypatch):
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'from-env')
    monkeypatch.setattr(
        AnthropicInsightsClient, '_resolve_setting', staticmethod(lambda _: '')
    )
    assert AnthropicInsightsClient._resolve_api_key() == 'from-env'
