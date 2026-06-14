# 变更日志 (Changelog)

## [v2.1.0] — 2026-06-14

### 新功能

- **Excel 白名单机制** (`config/watchlist_thresholds.xlsx`)
  - 新增四列 Excel 文件替代 `watchlists.yaml` 管理观察列表：
    - A 列：`watchlist_name`（来自 IBKR Gateway 实时读取）
    - B 列：`threshold_pct`（异动百分比阈值，人手设定）
    - C 列：`enabled`（1=启用扫描 / 0=排除跳过）
    - D 列：`company_count`（每次扫描结束后自动更新公司数量）
  - 新 watchlist 自动发现并追加到 Excel（默认阈值 5%、默认启用）
  - 配置项新增 `settings.yaml` 中 `watchlist_excel` 节（路径 + 默认阈值）

- **新闻按 Ticker 分发路由**（STOCK_MODE）
  - 每篇新闻文章按标题+摘要中的 ticker 提及数分类：
    - >=3 个 ticker → 共享背景池（每人 1 篇）
    - 1-2 个 ticker → 分配给对应股票（每人最多 2 篇专属）
    - 0 个 → 共享背景池
  - 每只股票收到专属新闻而非所有股票共享同一段文本

### 重构

- **`src/main.py` — `_run_scan` 拆分为 7 个方法**
  - `_run_scan()`：编排器（68 行 → 30 行）
  - `_dispatch_analysis()`：按模式路由
  - `_handle_macro()`：宏观分析 + PDF + 深层分析
  - `_handle_sector()`：行业分析 + PDF + 深层分析
  - `_handle_stock()`：逐股分析 + 逐股 PDF
  - `_conditionally_trigger_deep()`：深层分析触发判断
  - `_update_wl_company_counts()`：扫描后更新 D 列

- **`src/main.py` — `_fetch_news_real` 拆分为 4 个方法**
  - `_fetch_news_real()`：入口，按模式分发
  - `_fetch_news_for_mode()`：MACRO/SECTOR 模式（返回 str）
  - `_fetch_news_per_ticker()`：STOCK 模式 ticker 感知分发（返回 dict）
  - `_format_news_items()`：NewsItem 列表 → AI 可消费文本

### 优化

- **`src/ibkr/client.py` — 批量 conid 解析**
  - `_resolve_conids` 从 N 次串行 HTTP 请求改为 1 次批量请求（逗号分隔 symbol）
  - 批量失败时自动回退到串行模式

- **`src/ibkr/client.py` — 精简市场数据字段**
  - `get_market_data_batch` 从请求 10 个字段缩减为 3 个：Open、Last、PrevClose
  - 所有硬编码字段码替换为 `_MARKET_FIELDS` 命名常量字典

- **`src/ibkr/models.py` — 精简 `MarketSnapshot`**
  - 移除未使用的 `volume`、`high`、`low` 字段
  - 仅保留 `ticker`、`open`、`last`、`prev_close`、`timestamp`

### Bug 修复

- **评级扫描器运行时崩溃** (`src/rating/scanner.py`)
  - 修复未定义变量 `ib_wls` → 改为 `wl_config.watchlists`
  - 补充缺失的 `IBKRClient` import

- **AI 分析器模型名不匹配** (`src/analysis/analyzer.py`)
  - 硬编码 `"gpt-4o"` 在 DeepSeek API 中无效
  - 新增 `_model_map`：`"deepseek"` → `"deepseek-chat"`，`"gemini"` → `"gpt-4o"`

- **IBKR 系统观察列表过滤** (`src/ibkr/client.py`)
  - 已读取 `user_lists` 排除 28 个只读系统列表
  - 新增显式 `read_only` 检查作为双保险

- **STOCK_MODE PDF 重复生成** (`src/main.py`)
  - 重构后移除多余的 `reports[0]` 表层 PDF（级联逻辑三种模式互斥，无需额外文件）

### 新增文件

| 文件 | 说明 |
|------|------|
| `config/watchlist_thresholds.xlsx` | 观察列表白名单（四列 Excel） |

### 修改文件

| 文件 | 改动内容 |
|------|----------|
| `config/settings.yaml` | 新增 `watchlist_excel` 配置节 |
| `src/config/schema.py` | 新增 `WatchlistExcelConfig` Pydantic 模型 + `AppConfig` 字段 |
| `src/config/loader.py` | 新增 4 个 Excel 读写函数 |
| `src/scanner/monitor.py` | `_build_wl_map` 改为 Excel 白名单机制 |
| `src/main.py` | 拆分 `_run_scan` + 新闻按 ticker 路由 + D 列更新 |
| `src/ibkr/client.py` | 批量 conid + 精简字段 + 命名常量 |
| `src/ibkr/models.py` | 精简 `MarketSnapshot` 数据类 |
| `src/analysis/analyzer.py` | 模型名映射修复 |
| `src/rating/scanner.py` | 修复未定义变量 + 补充 import |