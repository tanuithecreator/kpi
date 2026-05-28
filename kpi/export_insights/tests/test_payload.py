"""
Phase 3 payload-builder tests.

Phase 4 will add tests against the real Anthropic client; this file
only exercises the deterministic payload assembly (schema slice,
PII redaction, sampling, token-budget guard).
"""

from __future__ import annotations

import random

from kpi.export_insights.payload import (
    DEFAULT_SAMPLE_SIZE,
    MAX_SAMPLE_SIZE,
    _redact_row,
    _redact_scalar,
    _stratified_sample,
    build_payload,
)


class _StubVersion:
    """A version-like object exposing to_formpack_schema()."""

    def __init__(self, schema):
        self._schema = schema

    def to_formpack_schema(self):
        return self._schema


class _StubAsset:
    uid = 'aTESTUID000000000000'
    name = 'Stub Asset'
    has_deployment = False

    def __init__(self, schema=None):
        if schema is not None:
            self.latest_deployed_version = _StubVersion(schema)


def test_redact_scalar_replaces_email_and_phone():
    assert _redact_scalar('contact me at jane@example.com please') == (
        'contact me at [REDACTED:email] please'
    )
    assert _redact_scalar('call +254 712 345 678 today').startswith('call [REDACTED:phone]')
    assert _redact_scalar(42) == 42
    assert _redact_scalar(None) is None


def test_redact_row_recurses_and_drops_structural_keys():
    row = {
        '_id': 99,
        '_submission_time': '2026-05-11T10:00:00',
        'name': 'Sam',
        'email': 'sam@example.com',
        'address': {
            'street': '5 Test Rd',
            'phone': '0712345678',
        },
        'family': [
            {'email': 'rel@example.org'},
            'sibling: 0712 999 999',
        ],
    }
    out = _redact_row(row)
    assert '_id' not in out
    assert '_submission_time' not in out
    assert out['email'] == '[REDACTED:email]'
    assert out['address']['phone'].startswith('[REDACTED:phone]')
    assert out['family'][0]['email'] == '[REDACTED:email]'
    assert '[REDACTED:phone]' in out['family'][1]


def test_redact_row_respects_allow_list():
    row = {'email': 'keep@example.com', 'note': 'reach me at drop@example.com'}
    out = _redact_row(row, allow_fields={'email'})
    assert out['email'] == 'keep@example.com'
    assert out['note'] == 'reach me at [REDACTED:email]'


def test_build_payload_keeps_phase2_contract_for_stub_asset():
    asset = _StubAsset()
    submissions = [{'_id': i} for i in range(3)]
    payload = build_payload(asset, submission_stream=submissions)

    assert payload['asset']['uid'] == _StubAsset.uid
    assert payload['aggregates']['submission_count'] == 3
    assert payload['sample']['strategy'] == 'none'
    assert payload['truncated_for_token_budget'] is False
    assert payload['schema'] == {'fields': [], 'choices': {}, 'languages': []}


def test_build_payload_extracts_schema_when_version_present():
    schema = {
        'content': {
            'survey': [
                {'type': 'select_one', 'name': 'region', 'label': 'Region',
                 'select_from_list_name': 'regions', 'required': True},
                {'type': 'integer', 'name': 'age', 'label': 'Age'},
                {'type': 'begin_group', 'name': 'g1'},
                {'type': 'end_group'},
            ],
            'choices': [
                {'list_name': 'regions', 'name': 'north', 'label': 'North'},
                {'list_name': 'regions', 'name': 'south', 'label': 'South'},
            ],
            'translations': ['English (en)'],
        }
    }
    asset = _StubAsset(schema=schema)
    payload = build_payload(asset, submission_stream=[{'_id': 1}])

    fields = payload['schema']['fields']
    assert [f['name'] for f in fields] == ['region', 'age']
    assert payload['schema']['choices']['regions'] == [
        {'name': 'north', 'label': 'North'},
        {'name': 'south', 'label': 'South'},
    ]
    assert payload['schema']['languages'] == ['English (en)']


def test_stratified_sample_balances_buckets():
    schema_fields = [{'name': 'region', 'type': 'select_one'}]
    submissions = (
        [{'region': 'north', '_id': i} for i in range(20)]
        + [{'region': 'south', '_id': 100 + i} for i in range(20)]
        + [{'region': 'east', '_id': 200 + i} for i in range(20)]
    )
    rng = random.Random(42)
    picked, strategy = _stratified_sample(submissions, schema_fields, 9, rng)

    assert strategy == 'stratified'
    assert len(picked) == 9
    regions = [r['region'] for r in picked]
    assert regions.count('north') == 3
    assert regions.count('south') == 3
    assert regions.count('east') == 3


def test_stratified_sample_falls_back_to_random_without_select_one():
    schema_fields = [{'name': 'note', 'type': 'text'}]
    submissions = [{'_id': i} for i in range(50)]
    picked, strategy = _stratified_sample(
        submissions, schema_fields, 5, random.Random(1)
    )
    assert strategy == 'random'
    assert len(picked) == 5


def test_build_payload_opt_in_sample_is_pii_redacted():
    schema = {
        'content': {
            'survey': [
                {'type': 'select_one', 'name': 'region',
                 'select_from_list_name': 'regions'},
            ],
            'choices': [{'list_name': 'regions', 'name': 'north'}],
        }
    }
    asset = _StubAsset(schema=schema)
    submissions = [
        {'region': 'north', 'email': f'user{i}@example.com', '_id': i}
        for i in range(10)
    ]
    payload = build_payload(
        asset,
        submission_stream=submissions,
        share_raw_rows=True,
        sample_size=4,
        rng=random.Random(0),
    )
    assert payload['sample']['strategy'] in {'stratified', 'random', 'full'}
    assert payload['sample']['rows']
    for row in payload['sample']['rows']:
        assert row['email'] == '[REDACTED:email]'
        assert '_id' not in row


def test_build_payload_sample_disabled_by_default():
    asset = _StubAsset()
    submissions = [{'email': 'sensitive@example.com'} for _ in range(5)]
    payload = build_payload(asset, submission_stream=submissions)
    assert payload['sample']['rows'] == []
    assert payload['sample']['strategy'] == 'none'


def test_build_payload_caps_sample_size_to_max():
    schema = {'content': {'survey': [], 'choices': []}}
    asset = _StubAsset(schema=schema)
    submissions = [{'_id': i} for i in range(2000)]
    payload = build_payload(
        asset,
        submission_stream=submissions,
        share_raw_rows=True,
        sample_size=10_000,  # over MAX
        rng=random.Random(0),
    )
    assert len(payload['sample']['rows']) <= MAX_SAMPLE_SIZE


def test_build_payload_token_budget_drops_sample_when_oversized():
    schema = {'content': {'survey': [], 'choices': []}}
    asset = _StubAsset(schema=schema)
    submissions = [
        {'free_text': 'x' * 2000, '_id': i} for i in range(50)
    ]
    payload = build_payload(
        asset,
        submission_stream=submissions,
        share_raw_rows=True,
        sample_size=DEFAULT_SAMPLE_SIZE,
        token_budget_chars=10_000,  # force the guard
        rng=random.Random(0),
    )
    assert payload['truncated_for_token_budget'] is True
    assert payload['sample']['rows'] == []
    assert payload['sample']['strategy'] == 'dropped_for_token_budget'


# --- Security audit follow-ups (2026-05-28) --------------------------------

def test_redact_phone_catches_no_separator_local_number():
    """Bare 9-digit local mobiles (e.g. Kenya '712345678') must redact."""
    assert _redact_scalar('reach me at 712345678 today') == (
        'reach me at [REDACTED:phone] today'
    )


def test_redact_phone_catches_no_separator_with_country_prefix():
    assert _redact_scalar('+254712345678 is mine') == (
        '[REDACTED:phone] is mine'
    )


def test_redact_phone_does_not_match_4_digit_years():
    """`2026` shouldn't trip the phone regex."""
    out = _redact_scalar('submitted in 2026 around 14:30')
    assert '[REDACTED' not in out


def test_redact_row_depth_cap_short_circuits():
    """A pathologically nested payload must not blow the stack."""
    deep: dict = {'leaf': 'jane@example.com'}
    for _ in range(50):
        deep = {'nest': deep}
    out = _redact_row(deep)
    # The function returns; whatever is past the cap is dropped to {}.
    assert isinstance(out, dict)


def test_system_prompt_warns_against_prompt_injection():
    """Defense-in-depth: system prompt explicitly marks user content as data."""
    from kpi.export_insights.client import _SYSTEM_INSTRUCTIONS
    assert 'trust boundary' in _SYSTEM_INSTRUCTIONS.lower()
    assert 'ignore previous instructions' in _SYSTEM_INSTRUCTIONS.lower()
