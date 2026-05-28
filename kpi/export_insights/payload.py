"""
Payload builder for AI insights.

Produces the dict handed to InsightsClient.generate(). Sections:

- asset:      uid + name.
- schema:     fields (name/type/label/required), choice lists, languages.
- aggregates: submission_count + per-question frequencies / numeric stats
              (delegated to kobo.apps.reports.report_data.data_by_identifiers).
- sample:     stratified raw rows, opt-in via share_raw_rows. PII-redacted
              before inclusion. Disabled by default.

A char-count proxy guards against token blowups: if the serialized payload
exceeds the budget, the raw sample is dropped and `truncated_for_token_budget`
is flipped on so renderers can surface the truncation.
"""

from __future__ import annotations

import json
import random
import re
from collections.abc import Iterable, Mapping
from typing import Any

_EMAIL_RE = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
# Phone-ish: catches separator-rich numbers, +country-prefixed numbers, and
# plain 9-15 digit runs (e.g., Kenya `0712345678` or `712345678`). The plain
# digit-run branch fires on 9+ consecutive digits, which avoids matching IDs
# / years (4 digits) but still catches mobile numbers entered without
# separators.
_PHONE_RE = re.compile(
    r'(?<!\d)('
    # +country, optional area, then 7+ digits with separators
    r'(?:\+\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?)\d{3,4}[\s.-]?\d{3,4}'
    r'|'
    # Plain digit run 9-15 (covers most international mobile formats)
    r'\d{9,15}'
    r')(?!\d)'
)
# Cap recursion depth defensively — a deeply nested repeat group or list
# should not cause a stack overflow.
_REDACT_MAX_DEPTH = 16

DEFAULT_SAMPLE_SIZE = 200
MAX_SAMPLE_SIZE = 500
# ~150k tokens at the rough 4-char/token heuristic.
TOKEN_BUDGET_CHAR_THRESHOLD = 600_000

# Structural fields we never want to feed the LLM as raw row content.
_SAMPLE_ROW_DROP_KEYS = {
    '_id', '_uuid', '_submitted_by', '_submission_time', '_validation_status',
    '_status', '_geolocation', '_attachments', '_xform_id_string',
    '_userform_id', 'meta/instanceID', 'formhub/uuid', '__version__',
}


def _redact_scalar(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    value = _EMAIL_RE.sub('[REDACTED:email]', value)
    value = _PHONE_RE.sub('[REDACTED:phone]', value)
    return value


def _redact_row(
    row: Mapping[str, Any],
    allow_fields: set[str] | None = None,
    depth: int = 0,
) -> dict[str, Any]:
    if depth > _REDACT_MAX_DEPTH:
        return {}
    out: dict[str, Any] = {}
    for key, value in row.items():
        if key in _SAMPLE_ROW_DROP_KEYS:
            continue
        if allow_fields and key in allow_fields:
            out[key] = value
            continue
        if isinstance(value, Mapping):
            out[key] = _redact_row(value, allow_fields, depth + 1)
        elif isinstance(value, list):
            out[key] = [
                _redact_row(item, allow_fields, depth + 1)
                if isinstance(item, Mapping)
                else _redact_scalar(item)
                for item in value
            ]
        else:
            out[key] = _redact_scalar(value)
    return out


def _schema_slice(asset) -> dict[str, Any]:
    version = (
        getattr(asset, 'latest_deployed_version', None)
        or getattr(asset, 'latest_version', None)
    )
    to_schema = getattr(version, 'to_formpack_schema', None)
    if not callable(to_schema):
        return {'fields': [], 'choices': {}, 'languages': []}
    try:
        schema = to_schema() or {}
    except Exception:
        return {'fields': [], 'choices': {}, 'languages': []}
    content = schema.get('content') or schema
    survey = content.get('survey') or []
    choices = content.get('choices') or []
    skip_types = {
        'begin_group', 'end_group', 'begin_repeat', 'end_repeat',
        'note', 'start', 'end', 'today', 'username', 'deviceid',
    }
    fields: list[dict[str, Any]] = []
    for row in survey:
        if not isinstance(row, Mapping):
            continue
        rtype = row.get('type')
        if not rtype or rtype in skip_types:
            continue
        fields.append({
            'name': row.get('name') or row.get('$autoname'),
            'type': rtype,
            'label': row.get('label'),
            'required': bool(row.get('required')),
            'select_from': row.get('select_from_list_name'),
        })
    choices_by_list: dict[str, list[dict[str, Any]]] = {}
    for choice in choices:
        if not isinstance(choice, Mapping):
            continue
        list_name = choice.get('list_name')
        if not list_name:
            continue
        choices_by_list.setdefault(list_name, []).append({
            'name': choice.get('name'),
            'label': choice.get('label'),
        })
    return {
        'fields': fields,
        'choices': choices_by_list,
        'languages': content.get('translations') or [],
    }


def _aggregates_slice(asset, submissions: list[dict]) -> dict[str, Any]:
    out: dict[str, Any] = {
        'submission_count': len(submissions),
        'per_question': {},
    }
    if not getattr(asset, 'has_deployment', False) or not submissions:
        return out
    try:
        from kobo.apps.reports.report_data import data_by_identifiers
    except ImportError:
        return out
    try:
        stats = data_by_identifiers(asset, submission_stream=iter(submissions))
    except Exception:
        return out
    for entry in stats:
        name = entry.get('name')
        if not name:
            continue
        data = entry.get('data') or {}
        row = entry.get('row') or {}
        out['per_question'][name] = {
            'type': row.get('type'),
            'responses': list(data.get('responses') or []),
            'frequencies': list(data.get('frequencies') or []),
            'percentages': list(data.get('percentages') or []),
            'mean': data.get('mean'),
            'median': data.get('median'),
            'mode': data.get('mode'),
            'stdev': data.get('stdev'),
            'total_count': data.get('total_count'),
            'not_provided': data.get('not_provided'),
        }
    return out


def _stratified_sample(
    submissions: list[dict],
    schema_fields: list[dict],
    sample_size: int,
    rng: random.Random,
) -> tuple[list[dict], str]:
    if sample_size >= len(submissions):
        return list(submissions), 'full'
    strat_field = next(
        (f['name'] for f in schema_fields if f.get('type') == 'select_one'),
        None,
    )
    if not strat_field:
        return rng.sample(submissions, sample_size), 'random'
    buckets: dict[Any, list[dict]] = {}
    for row in submissions:
        buckets.setdefault(row.get(strat_field), []).append(row)
    if len(buckets) <= 1:
        return rng.sample(submissions, sample_size), 'random'
    out: list[dict] = []
    per_bucket = max(1, sample_size // len(buckets))
    for bucket in buckets.values():
        out.extend(rng.sample(bucket, min(per_bucket, len(bucket))))
    if len(out) < sample_size:
        picked_ids = {id(r) for r in out}
        remaining = [r for r in submissions if id(r) not in picked_ids]
        if remaining:
            out.extend(
                rng.sample(remaining, min(sample_size - len(out), len(remaining)))
            )
    return out[:sample_size], 'stratified'


def _approx_char_count(obj: Any) -> int:
    try:
        return len(json.dumps(obj, default=str, ensure_ascii=False))
    except (TypeError, ValueError):
        return 0


def build_payload(
    asset,
    submission_stream: Iterable[dict] | None = None,
    *,
    share_raw_rows: bool = False,
    sample_size: int = DEFAULT_SAMPLE_SIZE,
    pii_allow_fields: set[str] | None = None,
    token_budget_chars: int = TOKEN_BUDGET_CHAR_THRESHOLD,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    submissions = list(submission_stream) if submission_stream is not None else []
    rng = rng or random.Random(0)

    schema = _schema_slice(asset)
    aggregates = _aggregates_slice(asset, submissions)

    sample_rows: list[dict] = []
    sample_strategy = 'none'
    if share_raw_rows and submissions:
        bounded = min(max(int(sample_size), 1), MAX_SAMPLE_SIZE)
        picked, sample_strategy = _stratified_sample(
            submissions, schema['fields'], bounded, rng
        )
        sample_rows = [_redact_row(row, pii_allow_fields) for row in picked]

    payload: dict[str, Any] = {
        'asset': {
            'uid': getattr(asset, 'uid', None),
            'name': getattr(asset, 'name', None),
        },
        'schema': schema,
        'aggregates': aggregates,
        'sample': {'rows': sample_rows, 'strategy': sample_strategy},
        'truncated_for_token_budget': False,
    }
    if sample_rows and _approx_char_count(payload) > token_budget_chars:
        payload['sample'] = {'rows': [], 'strategy': 'dropped_for_token_budget'}
        payload['truncated_for_token_budget'] = True
    return payload
