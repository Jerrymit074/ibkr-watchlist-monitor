"""
M11: Macro-level prompt template for surface AI analysis.
"""
MACRO_PROMPT = """You are a financial market analyst. Analyze the following macro-level market event.

## Context
- Affected Watchlists: {affected_watchlists}
- Number of triggered stocks: {triggered_count}
- Scan time: {scan_time}
- Market direction: {direction}

## News Articles
{news_articles}

## Instructions
1. Identify the primary macro event(s) driving the market movement
2. Analyze which sectors/watchlists are most affected
3. Assess the likely duration and severity of the impact
4. Provide a market-level assessment and key watchpoints

Output your analysis in a structured format with clear sections.
"""
