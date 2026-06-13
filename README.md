# IBKR Watchlist Monitor

IBKR Watchlist 波动监控与智能分析系统

## Overview

Automated monitoring and deep analysis system connected to IBKR trading accounts. Scans watchlists twice daily (10:00 ET + 16:00 ET) for price volatility, fetches news, performs AI-based root cause analysis (macro/sector/company), and generates structured PDF reports.

### Architecture

```
5 Layers · 18 Modules · 3 Pipelines

Phase 1  Infrastructure    M1 Config, M2 IBKR Gateway, M3 Logger, M4 Market Engine, M7 Scheduler, M18 File Binder
Phase 2  Monitoring Core   M5 Gap Engine, M6 Scanner, M8 Cascade Analyzer
Phase 3  News + Surface AI  M9 News Fetcher, M10 Dedup, M11 Surface AI, M12a/b PDF (ReportLab + WeasyPrint)
Phase 4  Deep Analysis      M13 Dispatcher, M14 Model Router, M15 Interactive, M16 Smart Filter
Phase 5  Weekly Rating      M17 Rating Scanner
```

### Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Configure
# Edit config/settings.yaml and config/watchlists.yaml
# Set environment variables:
export GEMINI_API_KEY="your-gemini-key"
export DEEPSEEK_API_KEY="your-deepseek-key"
export OPENAI_API_KEY="your-openai-key"

# 3. Ensure IBKR TWS/IB Gateway is running with API enabled

# 4. Dry-run to verify
python run.py --dry-run

# 5. Run the monitor
python run.py
```

### Key Features

- **WL-specific thresholds**: Each watchlist has independent volatility thresholds (YAML hot-reload, no restart needed)
- **Overnight gap filter**: B-scheme directional/backfill gap classification
- **Cascade analysis**: Auto-determines MACRO/SECTOR/STOCK analysis mode
- **News dedup**: 4-stage pipeline (URL → SimHash → Cosine → Perspective) → ≤3 articles
- **Dual-track PDF**: ReportLab for surface reports, Markdown→WeasyPrint for deep analysis
- **Dual-model AI**: Gemini + DeepSeek with automatic bidirectional fallback
- **Same-day dedup**: Prevents re-analyzing stocks already processed today
- **Deep analysis**: Only triggered for MACRO/SECTOR + DOWN direction + Class_A stocks

### Directory Structure

```
├── config/
│   ├── settings.yaml          # System settings (market hours, thresholds, etc.)
│   └── watchlists.yaml        # Watchlist definitions with symbols and thresholds
├── src/
│   ├── main.py                # M7: APScheduler-based main orchestrator
│   ├── config/                # M1: Config loader + Pydantic schema + hot-reload
│   ├── ibkr/                  # M2: IBKR gateway client + data models
│   ├── market/                # M4: Market session engine + M5: Gap engine
│   ├── scanner/               # M6: Scanner + threshold + M8: Cascade + dedup
│   ├── news/                  # M9/M10: News fetching + dedup (stub)
│   ├── analysis/              # M11: Surface AI + prompt templates + M13 deep prompt
│   ├── deep_analysis/         # M13 Dispatcher + M14 Router + M15 Interactive + M16 Filter
│   ├── report/                # M12a/b: ReportLab + WeasyPrint PDF generation + CSS
│   ├── rating/                # M17: Weekly rating scanner
│   ├── options/               # M18: File binder (ticker case normalization)
│   └── utils/                 # M3: Loguru-based JSON logger
├── output/                    # Surface PDF output
├── Investor_opportunity/      # Deep analysis PDF output
├── logs/                      # JSON structured logs (30-day rotation)
├── tests/
│   └── test_core.py           # Core module tests (M1/M5/M6/M8/M16/M18)
├── analyst.txt                # AI analyst system instructions
├── Company in-depth analysis results/  # Class_A/B/C deep research reports
├── run.py                     # CLI entry point
├── requirements.txt
├── Dockerfile
└── README.md
```
