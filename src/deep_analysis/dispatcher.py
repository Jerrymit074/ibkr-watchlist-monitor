"""
M13: Deep Analysis Dispatcher - orchestrates the deep analysis pipeline.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Optional
from pathlib import Path

from src.config.loader import get_config
from src.scanner.monitor import TriggeredStock
from src.scanner.cascade import AnalysisMode
from src.options.binder import find_report_by_class
from src.deep_analysis.model_client import ModelClient
from src.deep_analysis.interactive import InteractiveSelector, SelectableStock
from src.deep_analysis.report_filter import filter_report, FilterResult
from src.analysis.prompts_deep import DEEP_ANALYSIS_PROMPT
from src.scanner.dedup_daily import dedup_table
from src.utils.logger import logger


@dataclass
class DeepAnalysisResult:
    ticker: str
    filter_result: Optional[FilterResult] = None
    analysis_text: str = ""
    pdf_generated: bool = False
    pdf_path: Optional[str] = None
    error: Optional[str] = None


class DeepAnalysisDispatcher:
    """Orchestrates the deep analysis pipeline for Class_A stocks."""

    def __init__(self):
        self._model_client = ModelClient()
        self._selector = InteractiveSelector()

    def should_trigger(
        self,
        mode: AnalysisMode,
        direction: str,
        triggered: List[TriggeredStock],
    ) -> bool:
        """
        Check if deep analysis should be triggered.
        Conditions: MACRO/SECTOR mode AND direction=DOWN AND has Class_A stocks.
        """
        if mode not in (AnalysisMode.MACRO_MODE, AnalysisMode.SECTOR_MODE):
            return False
        if direction != "DOWN":
            return False

        # Check for Class_A stocks
        class_a_stocks = self._find_class_a(triggered)
        return len(class_a_stocks) > 0

    def _find_class_a(self, triggered: List[TriggeredStock]) -> List[TriggeredStock]:
        """Filter triggered stocks to those with Class_A reports."""
        result = []
        for ts in triggered:
            report_path = find_report_by_class(ts.ticker, "A")
            if report_path is not None:
                ts.is_class_a = True
                result.append(ts)
        return result

    def _load_analyst_instructions(self) -> str:
        """Load the analyst.txt system instructions."""
        cfg = get_config().deep_analysis
        prompt_path = Path(cfg.prompt_file)
        if not prompt_path.exists():
            prompt_path = Path(__file__).resolve().parent.parent.parent / cfg.prompt_file
        if prompt_path.exists():
            return prompt_path.read_text(encoding="utf-8")
        return ""

    def _load_surface_report(self, pdf_path: Optional[str]) -> str:
        """Load surface analysis report content (placeholder)."""
        if pdf_path:
            return f"Surface analysis report available at: {pdf_path}"
        return "No surface analysis report available."

    def _load_company_report(self, ticker: str) -> str:
        """Load the Class_A deep research .docx for a ticker."""
        report_path = find_report_by_class(ticker, "A")
        if report_path:
            try:
                # For now, read raw text; in production, use python-docx
                import docx
                doc = docx.Document(str(report_path))
                return "\n".join([p.text for p in doc.paragraphs])
            except ImportError:
                return f"Company report file: {report_path}"
            except Exception as e:
                logger.warning(f"Failed to read report for {ticker}: {e}")
                return f"Company report available at: {report_path}"
        return ""

    def run_deep_analysis_pipeline(
        self,
        mode: AnalysisMode,
        triggered: List[TriggeredStock],
        surface_report_path: Optional[str] = None,
    ) -> List[DeepAnalysisResult]:
        """
        Execute the full deep analysis pipeline:
        find Class_A → interactive select → LLM → filter → PDF.
        """
        class_a = self._find_class_a(triggered)
        logger.info(f"Found {len(class_a)} Class_A stocks for deep analysis")

        if not class_a:
            return []

        # Interactive selection
        candidates = [
            SelectableStock(
                ticker=s.ticker,
                watchlist_name=s.watchlist_name,
                delta_pct=s.delta_pct,
                class_letter="A",
            )
            for s in class_a
        ]
        selected = self._selector.select(candidates)
        selected_tickers = {s.ticker for s in selected}

        # Load analyst instructions
        analyst_instructions = self._load_analyst_instructions()
        surface_report = self._load_surface_report(surface_report_path)

        results: List[DeepAnalysisResult] = []

        for stock in class_a:
            if stock.ticker not in selected_tickers:
                continue

            # Skip if already analyzed today
            if dedup_table.contains(stock.ticker):
                logger.info(f"Skipping {stock.ticker} - already in today's dedup table")
                continue

            result = DeepAnalysisResult(ticker=stock.ticker)
            try:
                company_report = self._load_company_report(stock.ticker)

                prompt = DEEP_ANALYSIS_PROMPT.format(
                    analyst_instructions=analyst_instructions,
                    surface_report=surface_report,
                    company_report=company_report,
                )

                llm_response = self._model_client.call_with_fallback(
                    prompt=prompt,
                    system_instructions=analyst_instructions,
                )

                result.analysis_text = llm_response
                result.filter_result = filter_report(llm_response)

                # Generate PDF if filter says yes
                if result.filter_result.should_generate_pdf:
                    pdf_path = self._generate_deep_pdf(stock.ticker, llm_response)
                    result.pdf_generated = True
                    result.pdf_path = pdf_path

                # Mark as analyzed for same-day dedup
                dedup_table.add(stock.ticker)

            except Exception as e:
                logger.error(f"Deep analysis failed for {stock.ticker}: {e}")
                result.error = str(e)

            results.append(result)

        logger.info(f"Deep analysis complete: {len(results)} stocks processed, "
                   f"{sum(1 for r in results if r.pdf_generated)} PDFs generated")
        return results

    def _generate_deep_pdf(self, ticker: str, analysis_text: str) -> Optional[str]:
        """Generate deep PDF using Markdown → WeasyPrint pipeline."""
        try:
            from src.report.md_renderer import render_markdown_to_pdf
            cfg = get_config().deep_analysis
            output_dir = Path(cfg.output_path)
            output_dir.mkdir(parents=True, exist_ok=True)

            from datetime import datetime
            date_str = datetime.now().strftime("%Y-%m-%d")
            filename = f"{ticker.upper()}_{date_str}.pdf"
            output_path = output_dir / filename

            render_markdown_to_pdf(analysis_text, str(output_path), ticker)
            logger.info(f"Deep PDF generated: {output_path}")
            return str(output_path)
        except ImportError:
            logger.warning("WeasyPrint not available; saving Markdown as fallback")
            output_dir = Path(get_config().deep_analysis.output_path)
            output_dir.mkdir(parents=True, exist_ok=True)
            from datetime import datetime
            date_str = datetime.now().strftime("%Y-%m-%d")
            md_path = output_dir / f"{ticker.upper()}_{date_str}.md"
            md_path.write_text(analysis_text, encoding="utf-8")
            return str(md_path)
        except Exception as e:
            logger.error(f"PDF generation failed for {ticker}: {e}")
            return None
