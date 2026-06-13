"""
M12a: Surface PDF Generator - ReportLab-based fixed-template PDF reports.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from datetime import datetime
from typing import List, Optional

from src.scanner.cascade import AnalysisMode
from src.config.loader import get_config
from src.utils.logger import logger


def generate_surface_pdf(
    report,
    scan_time: datetime,
    mode: AnalysisMode,
    triggered_count: int,
    output_dir: Optional[str] = None,
) -> str:
    """
    Generate a surface-level PDF report using ReportLab.

    Returns the path to the generated PDF.
    """
    cfg = get_config().output
    out_dir = Path(output_dir) if output_dir else Path(cfg.path)
    out_dir.mkdir(parents=True, exist_ok=True)

    timestamp = scan_time.strftime("%Y-%m-%d_%H%M")
    mode_label = "Macro" if mode == AnalysisMode.MACRO_MODE else "Sector" if mode == AnalysisMode.SECTOR_MODE else "Stock"

    if mode == AnalysisMode.STOCK_MODE and report.ticker:
        filename = f"{timestamp}_{report.watchlist_name or 'Unknown'}_{report.ticker}_Alert.pdf"
    else:
        filename = f"{timestamp}_{mode_label}_Alert.pdf"

    output_path = out_dir / filename

    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        from reportlab.lib.colors import HexColor

        doc = SimpleDocTemplate(
            str(output_path),
            pagesize=A4,
            rightMargin=20 * mm,
            leftMargin=20 * mm,
            topMargin=20 * mm,
            bottomMargin=20 * mm,
        )

        styles = getSampleStyleSheet()
        story = []

        # Summary line at top
        summary_style = ParagraphStyle(
            "SummaryLine",
            parent=styles["Normal"],
            fontSize=9,
            textColor=HexColor("#555555"),
            spaceAfter=12,
        )
        wl_names = []
        if report.affected_watchlists:
            wl_names = report.affected_watchlists
        elif report.sector_name:
            wl_names = [report.sector_name]
        elif report.watchlist_name:
            wl_names = [report.watchlist_name]

        summary = (
            f"[{mode_label}·{wl_names[0] if wl_names else 'N/A'}] "
            f"Triggered {triggered_count} stocks · {scan_time.strftime('%Y-%m-%d %H:%M ET')}"
        )
        story.append(Paragraph(summary, summary_style))

        # Title
        title_style = ParagraphStyle(
            "ReportTitle",
            parent=styles["Title"],
            fontSize=16,
            spaceAfter=16,
        )
        title_text = f"IBKR Watchlist Monitor — {mode_label} Alert"
        story.append(Paragraph(title_text, title_style))

        # Analysis content
        body_style = ParagraphStyle(
            "ReportBody",
            parent=styles["Normal"],
            fontSize=10,
            leading=14,
            spaceAfter=8,
        )
        if report.analysis_text:
            for paragraph in report.analysis_text.split("\n"):
                if paragraph.strip():
                    story.append(Paragraph(paragraph.strip(), body_style))

        if report.error:
            story.append(Paragraph(f"<b>Error:</b> {report.error}", body_style))

        doc.build(story)

    except ImportError:
        # Fallback: save as JSON
        logger.warning("ReportLab not available; saving JSON fallback")
        import json
        json_path = output_path.with_suffix(".json")
        json_path.write_text(json.dumps({
            "mode": mode.value,
            "ticker": report.ticker,
            "watchlist_name": report.watchlist_name,
            "sector_name": report.sector_name,
            "analysis_text": report.analysis_text,
            "scan_time": scan_time.isoformat(),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(json_path)

    except Exception as e:
        logger.error(f"PDF generation failed: {e}")
        import json
        json_path = output_path.with_suffix(".json")
        json_path.write_text(json.dumps({
            "mode": mode.value,
            "error": str(e),
            "analysis_text": report.analysis_text if hasattr(report, 'analysis_text') else "",
            "scan_time": scan_time.isoformat(),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(json_path)

    logger.info(f"Surface PDF generated: {output_path}")
    return str(output_path)
