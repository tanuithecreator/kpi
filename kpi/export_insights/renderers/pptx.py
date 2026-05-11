"""
PPTX renderer.

Multi-slide deck with the Verst green palette:

  1. Title slide (asset name + run timestamp).
  2. Executive summary.
  3..N. One slide per theme. If `theme.frequencies` is present, a
       matplotlib bar chart of the top buckets is embedded.
  N+1. Anomalies (table-style text block).
  N+2. Recommendations (numbered list).
  N+3. Source-available footer / Verst Forms wordmark.

Matplotlib is imported lazily because the chart slides are optional —
themes without `frequencies` skip chart rendering, and a missing
matplotlib install degrades to text-only slides rather than crashing.
"""

from __future__ import annotations

import io
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Emu, Inches, Pt

from kpi.export_insights.client import InsightsPayload

logger = logging.getLogger(__name__)

VERST_GREEN = RGBColor(0x1E, 0xA3, 0x73)
VERST_GREEN_DARK = RGBColor(0x0F, 0x7A, 0x52)
VERST_GREEN_BG = RGBColor(0xE6, 0xF5, 0xEE)
NAVY = RGBColor(0x0D, 0x1B, 0x2E)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
GRAY = RGBColor(0x6B, 0x73, 0x80)

_SLIDE_W = Inches(10)
_SLIDE_H = Inches(7.5)


def _set_slide_size(prs: Presentation) -> None:
    prs.slide_width = _SLIDE_W
    prs.slide_height = _SLIDE_H


def _add_blank_slide(prs: Presentation):
    return prs.slides.add_slide(prs.slide_layouts[6])


def _add_header_band(slide, height_in: float = 0.7) -> None:
    band = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, 0, 0, _SLIDE_W, Inches(height_in)
    )
    band.fill.solid()
    band.fill.fore_color.rgb = VERST_GREEN
    band.line.fill.background()
    band.shadow.inherit = False


def _add_footer(slide, text: str) -> None:
    box = slide.shapes.add_textbox(
        Inches(0.5), Inches(7.05), Inches(9), Inches(0.35)
    )
    tf = box.text_frame
    tf.word_wrap = False
    p = tf.paragraphs[0]
    p.text = text
    run = p.runs[0]
    run.font.size = Pt(9)
    run.font.color.rgb = GRAY


def _add_text(
    slide,
    text: str,
    *,
    left: float,
    top: float,
    width: float,
    height: float,
    size_pt: int = 14,
    bold: bool = False,
    color: RGBColor = NAVY,
    italic: bool = False,
) -> None:
    box = slide.shapes.add_textbox(
        Inches(left), Inches(top), Inches(width), Inches(height)
    )
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = text or ''
    if p.runs:
        run = p.runs[0]
        run.font.size = Pt(size_pt)
        run.font.bold = bold
        run.font.italic = italic
        run.font.color.rgb = color


def _add_brand_title(slide, title: str, subtitle: str | None = None) -> None:
    _add_header_band(slide)
    _add_text(
        slide, title,
        left=0.5, top=0.1, width=9, height=0.55,
        size_pt=20, bold=True, color=WHITE,
    )
    if subtitle:
        _add_text(
            slide, subtitle,
            left=0.5, top=0.85, width=9, height=0.4,
            size_pt=12, color=GRAY, italic=True,
        )


def _add_title_slide(prs: Presentation, payload: InsightsPayload, asset_name: str | None) -> None:
    slide = _add_blank_slide(prs)
    _add_header_band(slide, height_in=2.0)
    _add_text(
        slide, 'Verst Forms',
        left=0.5, top=0.4, width=9, height=0.7,
        size_pt=28, bold=True, color=WHITE,
    )
    _add_text(
        slide, 'AI Insights Report',
        left=0.5, top=1.1, width=9, height=0.7,
        size_pt=22, bold=False, color=WHITE,
    )
    _add_text(
        slide,
        asset_name or 'Untitled dataset',
        left=0.5, top=2.4, width=9, height=0.6,
        size_pt=20, bold=True, color=NAVY,
    )
    generated = datetime.now(timezone.utc).strftime('Generated %Y-%m-%d %H:%M UTC')
    _add_text(
        slide, generated,
        left=0.5, top=3.1, width=9, height=0.4,
        size_pt=12, color=GRAY, italic=True,
    )
    if payload.truncated_for_token_budget:
        _add_text(
            slide,
            'Note: raw row sample was dropped to fit the LLM token budget. '
            'Insights are based on schema + aggregates only.',
            left=0.5, top=6.4, width=9, height=0.5,
            size_pt=11, color=GRAY, italic=True,
        )


def _add_summary_slide(prs: Presentation, payload: InsightsPayload) -> None:
    slide = _add_blank_slide(prs)
    _add_brand_title(slide, 'Executive summary')
    _add_text(
        slide, payload.summary,
        left=0.5, top=1.2, width=9, height=5.7,
        size_pt=16,
    )
    _add_footer(slide, 'Verst Forms — AI Insights')


def _render_bar_chart_png(
    title: str, labels: Iterable[str], values: Iterable[float]
) -> bytes | None:
    try:
        import matplotlib

        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        logger.warning('matplotlib unavailable; skipping chart image for "%s"', title)
        return None

    labels = list(labels)[:8]
    values = list(values)[: len(labels)]
    if not labels or not values:
        return None

    fig, ax = plt.subplots(figsize=(7.5, 3.5), dpi=120)
    ax.barh(labels, values, color='#1EA373', edgecolor='#0F7A52')
    ax.set_title(title, color='#0F7A52', fontsize=13, weight='bold')
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.tick_params(colors='#0D1B2E')
    ax.invert_yaxis()
    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format='png', bbox_inches='tight', facecolor='white')
    plt.close(fig)
    buf.seek(0)
    return buf.read()


def _add_theme_slide(prs: Presentation, theme: dict[str, Any]) -> None:
    slide = _add_blank_slide(prs)
    name = theme.get('name', 'Theme')
    count = theme.get('count', 0)
    _add_brand_title(slide, name, subtitle=f'Count: {count}')

    exemplar = theme.get('exemplar')
    if exemplar:
        _add_text(
            slide, f'"{exemplar}"',
            left=0.5, top=1.3, width=9, height=1.5,
            size_pt=14, italic=True, color=NAVY,
        )

    labels = theme.get('chart_labels') or []
    values = theme.get('chart_values') or theme.get('frequencies') or []
    chart_png = _render_bar_chart_png(name, labels, values) if labels and values else None
    if chart_png:
        slide.shapes.add_picture(
            io.BytesIO(chart_png),
            Inches(0.5),
            Inches(3.0),
            width=Inches(9),
            height=Inches(3.5),
        )
    _add_footer(slide, 'Verst Forms — AI Insights')


def _add_anomalies_slide(prs: Presentation, payload: InsightsPayload) -> None:
    slide = _add_blank_slide(prs)
    _add_brand_title(slide, 'Anomalies')
    if not payload.anomalies:
        _add_text(
            slide, 'No anomalies detected.',
            left=0.5, top=1.4, width=9, height=0.6,
            size_pt=14, color=GRAY, italic=True,
        )
        return

    top = 1.3
    for anomaly in payload.anomalies[:8]:
        field = anomaly.get('field', '')
        value = anomaly.get('value', '')
        why = anomaly.get('why', '')
        _add_text(
            slide, f'{field} = {value}',
            left=0.5, top=top, width=9, height=0.4,
            size_pt=13, bold=True, color=VERST_GREEN_DARK,
        )
        _add_text(
            slide, why,
            left=0.7, top=top + 0.35, width=8.8, height=0.5,
            size_pt=12, color=NAVY,
        )
        top += 0.95
    _add_footer(slide, 'Verst Forms — AI Insights')


def _add_recommendations_slide(prs: Presentation, payload: InsightsPayload) -> None:
    slide = _add_blank_slide(prs)
    _add_brand_title(slide, 'Recommendations')
    if not payload.recommendations:
        _add_text(
            slide, 'No recommendations.',
            left=0.5, top=1.4, width=9, height=0.6,
            size_pt=14, color=GRAY, italic=True,
        )
        return
    top = 1.3
    for i, rec in enumerate(payload.recommendations[:8], start=1):
        priority = rec.get('priority', '')
        text = rec.get('text', '')
        header = f'{i}. [{priority}] ' if priority else f'{i}. '
        _add_text(
            slide, f'{header}{text}',
            left=0.5, top=top, width=9, height=0.7,
            size_pt=13, color=NAVY,
        )
        top += 0.75
    _add_footer(slide, 'Verst Forms — AI Insights')


def render_pptx(
    payload: InsightsPayload,
    out_path: str | Path,
    *,
    asset_name: str | None = None,
) -> Path:
    out_path = Path(out_path)
    prs = Presentation()
    _set_slide_size(prs)

    _add_title_slide(prs, payload, asset_name)
    _add_summary_slide(prs, payload)
    for theme in payload.themes:
        _add_theme_slide(prs, theme)
    _add_anomalies_slide(prs, payload)
    _add_recommendations_slide(prs, payload)

    prs.save(out_path)
    return out_path
