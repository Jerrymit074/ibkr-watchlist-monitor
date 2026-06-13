"""
M16: Intelligent Report Filter - LLM structured output judgment (v6.4).
Replaces keyword-based matching with direct LLM output field analysis.
"""
from __future__ import annotations
import json
import re
from dataclasses import dataclass
from typing import Optional

from src.config.loader import get_config
from src.utils.logger import logger


@dataclass
class FilterResult:
    should_generate_pdf: bool
    reason: str
    impact_level: str = "unknown"
    confidence: Optional[float] = None
    confidence_flag: Optional[str] = None  # "low_confidence" if confidence < 0.5


def extract_json(text: str) -> Optional[dict]:
    """Extract JSON from LLM response, handling markdown code fences."""
    # Try direct parse
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Try extracting from ```json ... ``` code block
    json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.DOTALL)
    if json_match:
        try:
            return json.loads(json_match.group(1))
        except json.JSONDecodeError:
            pass

    # Try regex extraction of bare {...}
    brace_match = re.search(r'\{.*\}', text, re.DOTALL)
    if brace_match:
        try:
            return json.loads(brace_match.group(0))
        except json.JSONDecodeError:
            pass

    return None


def filter_report(llm_response: str) -> FilterResult:
    """
    Analyze LLM structured output and determine whether to generate a PDF.
    v6.4: Reads impact_level, should_generate_pdf, and confidence from LLM JSON.
    """
    cfg = get_config().deep_analysis
    skip_levels = set(cfg.skip_on)  # ["major", "fundamental"]

    parsed = extract_json(llm_response)

    if parsed is None:
        logger.warning("Could not parse LLM response as JSON; defaulting to generate PDF")
        return FilterResult(
            should_generate_pdf=True,
            reason="JSON parse failed; generating PDF as safe fallback",
            confidence=0.5,
        )

    should_gen = parsed.get("should_generate_pdf", True)
    impact = parsed.get("impact_level", "unknown")
    confidence = parsed.get("confidence", 0.7)

    # LLM explicitly says don't generate
    if should_gen is False or str(should_gen).lower() == "false":
        return FilterResult(
            should_generate_pdf=False,
            reason=f"LLM self-assessed: should_generate_pdf=false, impact={impact}",
            impact_level=impact,
            confidence=confidence,
        )

    # Impact level in skip list (major / fundamental)
    if impact in skip_levels:
        return FilterResult(
            should_generate_pdf=False,
            reason=f"impact_level={impact} is in skip_on list",
            impact_level=impact,
            confidence=confidence,
        )

    # Low confidence flag
    if confidence is not None and confidence < 0.5:
        return FilterResult(
            should_generate_pdf=True,
            reason=f"impact_level={impact}, but confidence={confidence}<0.5 (low confidence)",
            impact_level=impact,
            confidence=confidence,
            confidence_flag="low_confidence",
        )

    # Normal: generate PDF
    return FilterResult(
        should_generate_pdf=True,
        reason=f"impact_level={impact}, should_generate_pdf=true, confidence={confidence}",
        impact_level=impact,
        confidence=confidence,
    )
