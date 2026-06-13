"""
M11: Sector-level prompt template for surface AI analysis.
"""
SECTOR_PROMPT = """You are a financial market analyst. Analyze the following sector/industry movement.

## Context
- Sector Name: {sector_name}
- Number of triggered stocks: {triggered_count}
- Triggered stocks: {triggered_symbols}
- Scan time: {scan_time}
- Market direction: {direction}

## News Articles
{news_articles}

## Instructions
1. Identify the primary factor(s) driving the sector movement
2. Analyze potential chain effects within the sector
3. Assess impact on individual stocks within the group
4. Identify any subsector divergences

Output your analysis in a structured format with clear sections.
"""
