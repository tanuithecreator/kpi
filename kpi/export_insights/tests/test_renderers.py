"""
Phase 3 renderer tests.

Cover the branded styling (Verst green header cells in XLSX, multi-slide
PPTX with chart images) and degenerate-input handling (empty themes,
truncated payloads).
"""

from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook
from pptx import Presentation
from pptx.util import Emu

from kpi.export_insights.client import InsightsPayload
from kpi.export_insights.renderers.pptx import render_pptx
from kpi.export_insights.renderers.xlsx import VERST_GREEN, render_xlsx


def _rich_payload(**overrides) -> InsightsPayload:
    base = {
        'summary': 'Findings across 240 submissions in three regions.',
        'themes': [
            {
                'name': 'Access to clean water',
                'count': 84,
                'exemplar': 'No tap in the village.',
                'chart_labels': ['North', 'South', 'East'],
                'chart_values': [40, 30, 14],
            },
            {
                'name': 'School attendance',
                'count': 51,
                'exemplar': 'Kids skip Fridays for market.',
            },
        ],
        'anomalies': [
            {'field': 'age', 'value': 215, 'why': 'Age above plausible cap.'},
        ],
        'recommendations': [
            {'priority': 'high', 'text': 'Deploy mobile water tanks.'},
            {'priority': 'med', 'text': 'Partner with local schools.'},
        ],
        'truncated_for_token_budget': False,
    }
    base.update(overrides)
    return InsightsPayload(**base)


def test_xlsx_header_cells_use_verst_green_fill(tmp_path: Path):
    out = tmp_path / 'styled.xlsx'
    render_xlsx(_rich_payload(), out)

    wb = load_workbook(out)
    insights = wb['Insights']
    # Header row is the first row whose cells are filled green.
    header_row = None
    for row_idx in range(1, 12):
        cell = insights.cell(row=row_idx, column=1)
        if cell.value == 'Theme':
            header_row = row_idx
            break
    assert header_row is not None, 'Theme header row not found'

    for col in range(1, 4):
        cell = insights.cell(row=header_row, column=col)
        fill = cell.fill
        assert fill.fgColor.rgb is not None
        assert fill.fgColor.rgb.upper().endswith(VERST_GREEN)


def test_xlsx_includes_truncation_note_when_payload_truncated(tmp_path: Path):
    payload = _rich_payload(truncated_for_token_budget=True)
    out = tmp_path / 'truncated.xlsx'
    render_xlsx(payload, out)

    wb = load_workbook(out)
    insights = wb['Insights']
    # The note lives in column A on row 4 (per renderer layout) or merged
    # nearby. Scan the first ten rows.
    found = False
    for row_idx in range(1, 11):
        cell = insights.cell(row=row_idx, column=1).value or ''
        if 'token budget' in str(cell).lower():
            found = True
            break
    assert found, 'truncation note not surfaced in XLSX'


def test_xlsx_recommendations_and_anomalies_sheets_have_headers(tmp_path: Path):
    out = tmp_path / 'sheets.xlsx'
    render_xlsx(_rich_payload(), out)

    wb = load_workbook(out)
    recs = wb['Recommendations']
    anom = wb['Anomalies']
    assert recs.cell(row=3, column=1).value == '#'
    assert recs.cell(row=3, column=2).value == 'Priority'
    assert recs.cell(row=3, column=3).value == 'Recommendation'
    assert anom.cell(row=3, column=1).value == 'Field'
    assert anom.cell(row=3, column=2).value == 'Value'
    assert anom.cell(row=3, column=3).value == 'Why'


def test_pptx_emits_title_summary_themes_anomalies_recommendations(tmp_path: Path):
    payload = _rich_payload()
    out = tmp_path / 'multi.pptx'
    render_pptx(payload, out, asset_name='Demo asset')

    prs = Presentation(out)
    # title + summary + 2 themes + anomalies + recommendations = 6
    assert len(prs.slides) == 6


def test_pptx_first_slide_contains_asset_name(tmp_path: Path):
    out = tmp_path / 'asset-name.pptx'
    render_pptx(_rich_payload(), out, asset_name='Demo asset XYZ')

    prs = Presentation(out)
    text_blobs = []
    for shape in prs.slides[0].shapes:
        if shape.has_text_frame:
            text_blobs.append(shape.text_frame.text)
    assert any('Demo asset XYZ' in t for t in text_blobs)


def test_pptx_theme_slide_embeds_chart_picture_when_data_present(tmp_path: Path):
    payload = _rich_payload()
    out = tmp_path / 'chart.pptx'
    render_pptx(payload, out)

    prs = Presentation(out)
    # Slide index 2 is the first theme slide (0:title, 1:summary, 2:theme0).
    theme_slide = prs.slides[2]
    pictures = [s for s in theme_slide.shapes if s.shape_type == 13]  # PICTURE
    assert pictures, 'expected a chart picture on the first theme slide'


def test_pptx_handles_empty_payload_gracefully(tmp_path: Path):
    payload = InsightsPayload(summary='No data yet.')
    out = tmp_path / 'empty.pptx'
    render_pptx(payload, out, asset_name='Empty')

    prs = Presentation(out)
    # title + summary + anomalies + recommendations = 4
    assert len(prs.slides) == 4


def test_pptx_slide_size_is_10_by_7_5_inches(tmp_path: Path):
    out = tmp_path / 'size.pptx'
    render_pptx(_rich_payload(), out)
    prs = Presentation(out)
    assert prs.slide_width == Emu(9144000)   # 10 in
    assert prs.slide_height == Emu(6858000)  # 7.5 in
