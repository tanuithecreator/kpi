"""
XLSX renderer.

Phase 2: appends three sheets (Insights, Recommendations, Anomalies) to a
source XLSX produced by formpack. If no source path is given, writes a
fresh workbook with just the insight sheets.

Phase 3: brand-styled headers (Verst green), rich layout, exemplars with
quote formatting.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook

from kpi.export_insights.client import InsightsPayload


def _write_insights_sheet(wb: Workbook, payload: InsightsPayload) -> None:
    sheet = wb.create_sheet('Insights')
    sheet['A1'] = 'Summary'
    sheet['A2'] = payload.summary
    sheet['A4'] = 'Themes'
    sheet.append([])
    sheet.append(['Theme', 'Count', 'Exemplar'])
    for theme in payload.themes:
        sheet.append(
            [theme.get('name', ''), theme.get('count', 0), theme.get('exemplar', '')]
        )


def _write_recommendations_sheet(wb: Workbook, payload: InsightsPayload) -> None:
    sheet = wb.create_sheet('Recommendations')
    sheet.append(['Priority', 'Recommendation'])
    for rec in payload.recommendations:
        sheet.append([rec.get('priority', ''), rec.get('text', '')])


def _write_anomalies_sheet(wb: Workbook, payload: InsightsPayload) -> None:
    sheet = wb.create_sheet('Anomalies')
    sheet.append(['Field', 'Value', 'Why'])
    for anomaly in payload.anomalies:
        sheet.append(
            [
                anomaly.get('field', ''),
                anomaly.get('value', ''),
                anomaly.get('why', ''),
            ]
        )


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
        # Drop the default empty sheet — we add our own.
        default = wb.active
        if default is not None and default.title == 'Sheet':
            wb.remove(default)

    _write_insights_sheet(wb, payload)
    _write_recommendations_sheet(wb, payload)
    _write_anomalies_sheet(wb, payload)
    wb.save(out_path)
    return out_path
