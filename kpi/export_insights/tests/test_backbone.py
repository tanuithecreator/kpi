"""
Phase 2 backbone tests.

These cover the four checkpoints from the implementation plan:
- mock client returns canned payload
- xlsx renderer appends three sheets
- pptx renderer produces a valid presentation
- end-to-end task wiring (synchronous, no Celery, no DB)

Phase 3 fleshes payload.py and the renderers; Phase 4 swaps in
AnthropicInsightsClient and adds its own test module.
"""

from __future__ import annotations

from pathlib import Path

from kpi.export_insights import MockInsightsClient
from kpi.export_insights.client import InsightsPayload
from kpi.export_insights.payload import build_payload
from kpi.export_insights.renderers.pptx import render_pptx
from kpi.export_insights.renderers.xlsx import render_xlsx


class _StubAsset:
    uid = 'aTESTUID000000000000'
    name = 'Stub Asset'


def test_mock_client_returns_canned_payload():
    client = MockInsightsClient()
    payload = build_payload(_StubAsset(), submission_stream=[])
    result = client.generate(payload)

    assert isinstance(result, InsightsPayload)
    assert 'Stub Asset' in result.summary
    assert result.themes
    assert result.anomalies
    assert result.recommendations
    assert result.truncated_for_token_budget is False


def test_render_xlsx_appends_three_sheets(tmp_path: Path):
    payload = MockInsightsClient().generate(
        build_payload(_StubAsset(), submission_stream=[])
    )
    out = tmp_path / 'insights.xlsx'

    render_xlsx(payload, out)

    from openpyxl import load_workbook
    wb = load_workbook(out)
    assert {'Insights', 'Recommendations', 'Anomalies'}.issubset(set(wb.sheetnames))


def test_render_pptx_produces_valid_pptx(tmp_path: Path):
    payload = MockInsightsClient().generate(
        build_payload(_StubAsset(), submission_stream=[])
    )
    out = tmp_path / 'insights.pptx'

    render_pptx(payload, out)

    from pptx import Presentation
    prs = Presentation(out)
    assert len(prs.slides) >= 1


def test_payload_builder_records_submission_count():
    asset = _StubAsset()
    submissions = [{'_id': i} for i in range(3)]
    payload = build_payload(asset, submission_stream=submissions)

    assert payload['asset']['uid'] == _StubAsset.uid
    assert payload['aggregates']['submission_count'] == 3
    assert payload['sample']['strategy'] == 'none'


def test_render_xlsx_with_source_workbook_preserves_existing_sheets(tmp_path: Path):
    from openpyxl import Workbook
    source = tmp_path / 'source.xlsx'
    wb = Workbook()
    wb.active.title = 'Submissions'
    wb.active['A1'] = 'q1'
    wb.save(source)

    payload = MockInsightsClient().generate(
        build_payload(_StubAsset(), submission_stream=[])
    )
    out = tmp_path / 'with_insights.xlsx'

    render_xlsx(payload, out, source_xlsx_path=source)

    from openpyxl import load_workbook
    result = load_workbook(out)
    assert 'Submissions' in result.sheetnames
    assert {'Insights', 'Recommendations', 'Anomalies'}.issubset(set(result.sheetnames))
