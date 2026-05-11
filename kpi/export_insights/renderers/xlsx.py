"""
XLSX renderer.

Appends three sheets — Insights, Recommendations, Anomalies — to a source
workbook (typically the formpack-produced submissions XLSX) and applies
Verst brand styling: green header bar, banded rows, exemplar quote
formatting, wrapped summary cell. If no source path is given, writes a
fresh workbook with just the insight sheets.

Phase 4 will add a "Provenance" sheet recording the LLM model, token
counts, and run timestamp once the Anthropic client lands.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from kpi.export_insights.client import InsightsPayload

# Brand palette (mirrors kpi/jsapp/scss/colors.scss after Phase 1a).
VERST_GREEN = '1EA373'
VERST_GREEN_DARK = '0F7A52'
VERST_GREEN_BG = 'E6F5EE'
NAVY = '0D1B2E'

_HEADER_FILL = PatternFill('solid', fgColor=VERST_GREEN)
_HEADER_FONT = Font(name='Calibri', size=12, bold=True, color='FFFFFF')
_BAND_FILL = PatternFill('solid', fgColor=VERST_GREEN_BG)
_TITLE_FONT = Font(name='Calibri', size=16, bold=True, color=VERST_GREEN_DARK)
_BODY_FONT = Font(name='Calibri', size=11, color=NAVY)
_EXEMPLAR_FONT = Font(name='Calibri', size=11, italic=True, color=NAVY)
_NOTE_FONT = Font(name='Calibri', size=11, italic=True, color='8A6D3B')
_WRAP_TOP = Alignment(wrap_text=True, vertical='top')
_CENTER = Alignment(horizontal='center', vertical='center')
_THIN = Side(border_style='thin', color='D0D7DE')
_CELL_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _style_header_row(sheet, row_idx: int, columns: int) -> None:
    for col in range(1, columns + 1):
        cell = sheet.cell(row=row_idx, column=col)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = _CENTER
        cell.border = _CELL_BORDER
    sheet.row_dimensions[row_idx].height = 22


def _band_data_rows(sheet, start_row: int, end_row: int, columns: int) -> None:
    for r in range(start_row, end_row + 1):
        for c in range(1, columns + 1):
            cell = sheet.cell(row=r, column=c)
            cell.border = _CELL_BORDER
            cell.alignment = _WRAP_TOP
            if (r - start_row) % 2 == 1:
                cell.fill = _BAND_FILL


def _set_column_widths(sheet, widths: list[int]) -> None:
    for i, w in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(i)].width = w


def _write_insights_sheet(wb: Workbook, payload: InsightsPayload) -> None:
    sheet = wb.create_sheet('Insights')
    sheet['A1'] = 'Executive summary'
    sheet['A1'].font = _TITLE_FONT
    sheet.merge_cells('A2:C2')
    summary_cell = sheet['A2']
    summary_cell.value = payload.summary
    summary_cell.alignment = _WRAP_TOP
    summary_cell.font = _BODY_FONT
    sheet.row_dimensions[2].height = 90

    next_row = 4
    if payload.truncated_for_token_budget:
        sheet.cell(
            row=next_row,
            column=1,
            value=(
                'Note: raw row sample was dropped to fit the LLM token '
                'budget. Insights are based on schema + aggregates only.'
            ),
        ).font = _NOTE_FONT
        sheet.merge_cells(
            start_row=next_row, start_column=1, end_row=next_row, end_column=3
        )
        next_row += 2

    header_row = next_row + 1
    sheet.cell(row=header_row, column=1, value='Theme')
    sheet.cell(row=header_row, column=2, value='Count')
    sheet.cell(row=header_row, column=3, value='Exemplar')
    _style_header_row(sheet, header_row, columns=3)

    data_start = header_row + 1
    for offset, theme in enumerate(payload.themes):
        r = data_start + offset
        sheet.cell(row=r, column=1, value=theme.get('name', ''))
        sheet.cell(row=r, column=2, value=theme.get('count', 0))
        ex_cell = sheet.cell(row=r, column=3, value=theme.get('exemplar', ''))
        ex_cell.font = _EXEMPLAR_FONT
    data_end = max(data_start, data_start + len(payload.themes) - 1)
    _band_data_rows(sheet, data_start, data_end, columns=3)
    _set_column_widths(sheet, [32, 10, 70])
    sheet.freeze_panes = sheet.cell(row=header_row + 1, column=1)


def _write_recommendations_sheet(wb: Workbook, payload: InsightsPayload) -> None:
    sheet = wb.create_sheet('Recommendations')
    sheet['A1'] = 'Recommendations'
    sheet['A1'].font = _TITLE_FONT

    header_row = 3
    sheet.cell(row=header_row, column=1, value='#')
    sheet.cell(row=header_row, column=2, value='Priority')
    sheet.cell(row=header_row, column=3, value='Recommendation')
    _style_header_row(sheet, header_row, columns=3)

    data_start = header_row + 1
    for offset, rec in enumerate(payload.recommendations):
        r = data_start + offset
        sheet.cell(row=r, column=1, value=offset + 1)
        sheet.cell(row=r, column=2, value=rec.get('priority', ''))
        sheet.cell(row=r, column=3, value=rec.get('text', ''))
    data_end = max(data_start, data_start + len(payload.recommendations) - 1)
    _band_data_rows(sheet, data_start, data_end, columns=3)
    _set_column_widths(sheet, [6, 14, 90])
    sheet.freeze_panes = sheet.cell(row=header_row + 1, column=1)


def _write_anomalies_sheet(wb: Workbook, payload: InsightsPayload) -> None:
    sheet = wb.create_sheet('Anomalies')
    sheet['A1'] = 'Anomalies'
    sheet['A1'].font = _TITLE_FONT

    header_row = 3
    sheet.cell(row=header_row, column=1, value='Field')
    sheet.cell(row=header_row, column=2, value='Value')
    sheet.cell(row=header_row, column=3, value='Why')
    _style_header_row(sheet, header_row, columns=3)

    data_start = header_row + 1
    for offset, anomaly in enumerate(payload.anomalies):
        r = data_start + offset
        sheet.cell(row=r, column=1, value=anomaly.get('field', ''))
        sheet.cell(row=r, column=2, value=str(anomaly.get('value', '')))
        sheet.cell(row=r, column=3, value=anomaly.get('why', ''))
    data_end = max(data_start, data_start + len(payload.anomalies) - 1)
    _band_data_rows(sheet, data_start, data_end, columns=3)
    _set_column_widths(sheet, [30, 30, 70])
    sheet.freeze_panes = sheet.cell(row=header_row + 1, column=1)


def render_xlsx(
    payload: InsightsPayload,
    out_path: str | Path,
    source_xlsx_path: str | Path | None = None,
) -> Path:
    out_path = Path(out_path)
    if source_xlsx_path is not None:
        shutil.copyfile(source_xlsx_path, out_path)
        wb = load_workbook(out_path)
    else:
        wb = Workbook()
        default = wb.active
        if default is not None and default.title == 'Sheet':
            wb.remove(default)

    _write_insights_sheet(wb, payload)
    _write_recommendations_sheet(wb, payload)
    _write_anomalies_sheet(wb, payload)
    wb.save(out_path)
    return out_path
