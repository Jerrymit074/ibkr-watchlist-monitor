"""
Basic test skeletons for core modules.
"""
import pytest


def test_config_loader():
    """M1: Config loading and validation."""
    from src.config.loader import ConfigManager, get_config, get_watchlists
    ConfigManager.load()
    cfg = get_config()
    assert cfg.markets.us.timezone == "America/New_York"
    assert cfg.gap_indicator.threshold_pct == 1.5
    assert cfg.cascade.multi_wl_count == 4

    wl = get_watchlists()
    assert len(wl.watchlists) > 0
    assert wl.watchlists[0].name


def test_config_threshold_for_ticker():
    """M1: Ticker → threshold lookup."""
    from src.config.loader import get_threshold_for_ticker
    assert get_threshold_for_ticker("NOW") == 7.0
    assert get_threshold_for_ticker("JNJ") == 2.5
    assert get_threshold_for_ticker("FAKE") is None


def test_gap_classify_no_gap():
    """M5: Gap classification."""
    from src.market.gapper import classify_gap, GapStatus
    from src.ibkr.models import MarketSnapshot
    snap = MarketSnapshot(ticker="TEST", open=200, prev_close=198, last=205)
    # gap = (200-198)/198 = 1.01% < 1.5% threshold
    assert classify_gap(snap) == GapStatus.NO_GAP


def test_gap_classify_directional():
    """M5: Gap directional — gap down + continuing down."""
    from src.market.gapper import classify_gap, GapStatus
    from src.ibkr.models import MarketSnapshot
    snap = MarketSnapshot(ticker="TEST", open=195, prev_close=200, last=192)
    assert classify_gap(snap) == GapStatus.GAP_DIRECTIONAL


def test_gap_classify_filled():
    """M5: Gap filled — price returns near prev_close."""
    from src.market.gapper import classify_gap, GapStatus
    from src.ibkr.models import MarketSnapshot
    snap = MarketSnapshot(ticker="TEST", open=195, prev_close=200, last=199)
    assert classify_gap(snap) == GapStatus.GAP_FILLED


def test_dedup_table():
    """M6: Daily dedup table."""
    from src.scanner.dedup_daily import DailyDedupTable
    table = DailyDedupTable()
    table.add("AAPL")
    assert table.contains("AAPL")
    assert table.contains("aapl")  # case insensitive
    assert not table.contains("MSFT")
    assert len(table) == 1
    table.clear()
    assert len(table) == 0


def test_cascade_macro():
    """M8: Cascade macro mode."""
    from src.scanner.cascade import analyze, AnalysisMode
    from src.scanner.monitor import TriggeredStock
    from src.market.gapper import GapStatus

    # 4 watchlists, each with 5+ triggers → MACRO
    triggered = []
    for wl in ["SaaS", "Semiconductor", "Healthcare", "Finance"]:
        for i in range(6):
            triggered.append(TriggeredStock(
                ticker=f"{wl[:4]}{i}",
                watchlist_name=wl,
                delta_pct=-8.0,
                direction="DOWN",
                gap_status=GapStatus.GAP_DIRECTIONAL,
            ))
    mode, ctx = analyze(triggered)
    assert mode == AnalysisMode.MACRO_MODE
    assert len(ctx["affected_watchlists"]) >= 4


def test_cascade_stock():
    """M8: Cascade stock mode (below thresholds)."""
    from src.scanner.cascade import analyze, AnalysisMode
    from src.scanner.monitor import TriggeredStock
    from src.market.gapper import GapStatus

    triggered = [
        TriggeredStock("AAPL", "Tech_LargeCap", -5.0, "DOWN", GapStatus.GAP_DIRECTIONAL),
        TriggeredStock("MSFT", "Tech_LargeCap", -6.0, "DOWN", GapStatus.GAP_DIRECTIONAL),
    ]
    mode, ctx = analyze(triggered)
    assert mode == AnalysisMode.STOCK_MODE


def test_filter_report():
    """M16: Structured output report filtering."""
    from src.deep_analysis.report_filter import filter_report
    import json

    # Moderate impact → generate
    resp = json.dumps({
        "impact_level": "moderate",
        "should_generate_pdf": True,
        "confidence": 0.85,
    })
    result = filter_report(resp)
    assert result.should_generate_pdf is True

    # Fundamental → skip
    resp = json.dumps({
        "impact_level": "fundamental",
        "should_generate_pdf": True,
        "confidence": 0.9,
    })
    result = filter_report(resp)
    assert result.should_generate_pdf is False

    # Low confidence
    resp = json.dumps({
        "impact_level": "minor",
        "should_generate_pdf": True,
        "confidence": 0.3,
    })
    result = filter_report(resp)
    assert result.should_generate_pdf is True
    assert result.confidence_flag == "low_confidence"


def test_binder_find_report():
    """M18: File binder ticker matching."""
    from src.options.binder import find_report_by_class, find_report_any_class

    # Class_A has LRCX-2026-06-01.docx
    result = find_report_any_class("LRCX")
    assert result is not None
    assert "LRCX" in result.name


def test_compute_delta():
    """M6: Delta computation."""
    from src.scanner.threshold import compute_delta
    from src.ibkr.models import MarketSnapshot
    snap = MarketSnapshot(ticker="TEST", last=105, prev_close=100)
    assert abs(compute_delta(snap) - 5.0) < 0.01


def test_threshold_triggered():
    """M6: Threshold trigger check."""
    from src.scanner.threshold import is_triggered
    from src.ibkr.models import MarketSnapshot
    snap = MarketSnapshot(ticker="TEST", last=108, prev_close=100)
    assert is_triggered(snap, 7.0) is True
    assert is_triggered(snap, 10.0) is False
