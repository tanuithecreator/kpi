"""
PPTX renderer.

Phase 2: writes a 1-slide placeholder deck with the Verst green title bar
so the export pipeline can produce a valid .pptx artifact end-to-end.

Phase 3: multi-slide template (title, summary, per-theme charts via
matplotlib, anomalies, recommendations) using a committed
verst-green.pptx master at kpi/kpi/export_insights/templates/.
"""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

from kpi.export_insights.client import InsightsPayload

VERST_GREEN = RGBColor(0x1E, 0xA3, 0x73)


def render_pptx(payload: InsightsPayload, out_path: str | Path) -> Path:
    out_path = Path(out_path)
    prs = Presentation()
    blank = prs.slide_layouts[6]
    slide = prs.slides.add_slide(blank)

    title_box = slide.shapes.add_textbox(
        Inches(0.5), Inches(0.4), Inches(9), Inches(0.8)
    )
    title_frame = title_box.text_frame
    title_frame.text = 'Verst Forms — AI Insights'
    title_run = title_frame.paragraphs[0].runs[0]
    title_run.font.size = Pt(28)
    title_run.font.bold = True
    title_run.font.color.rgb = VERST_GREEN

    body_box = slide.shapes.add_textbox(
        Inches(0.5), Inches(1.5), Inches(9), Inches(5)
    )
    body_frame = body_box.text_frame
    body_frame.word_wrap = True
    body_frame.text = payload.summary

    prs.save(out_path)
    return out_path
