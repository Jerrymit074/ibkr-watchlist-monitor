# IBKR Watchlist 波动监控与智能分析系统 — 模块化开发蓝图

> 基于架构设计文档 v6.3 | 2026-06-13  
> 本文档将系统拆解为可独立开发、独立测试的业务模块，每个模块附带输入/输出契约、依赖关系和自测标准。

---

## 总览：五层 · 十六模块 · 三条管线

```
┌──────────────────────────────────────────────────────────────┐
│ Phase 1  基础设施层         Phase 2  监测分析层              │
│                                                              │
│ ┌─────────┐ ┌──────────┐   ┌────────┐ ┌──────┐ ┌────────┐  │
│ │ M1 配置 │ │ M2 IBKR  │   │M4 市场 │ │M5 缺 │ │M6 扫描 │  │
│ │   管理  │ │   网关   │   │  引擎  │ │口引擎│ │  引擎  │  │
│ └─────────┘ └──────────┘   └────────┘ └──────┘ └────────┘  │
│                                │          │         │        │
│ ┌──────────┐ ┌───────────┐    └────┬─────┴────┬────┘        │
│ │ M3 日志  │ │M7 调度器  │         │          │             │
│ │   系统   │ │           │    ┌────▼──────────▼────┐        │
│ └──────────┘ └───────────┘    │   M8 级联分析器    │        │
│                                └────────┬──────────┘        │
├─────────────────────────────────────────┼───────────────────┤
│ Phase 3  新闻+表层AI                           │             │
│                                         ┌──────▼──────┐     │
│ ┌────────┐ ┌──────────┐ ┌───────────┐  │             │     │
│ │M9 新闻 │ │M10 去噪  │ │M11 表层AI │◄─┘             │     │
│ │  获取  │ │   管道   │ │   分析    │                │     │
│ └────────┘ └──────────┘ └─────┬─────┘                │     │
│                                │                      │     │
├────────────────────────────────┼──────────────────────┤     │
│ Phase 4  PDF + 深层分析        │                      │     │
│                        ┌───────▼────────┐             │     │
│ ┌─────────┐           │ M12 PDF 生成器 │             │     │
│ │M13 深层 │◄──────────┤                │             │     │
│ │分析调度 │           └────────────────┘             │     │
│ └────┬────┘                                          │     │
│      │                                               │     │
│ ┌────▼──────┐ ┌──────────┐ ┌────────────┐           │     │
│ │M14 模型  │ │M15 交互  │ │M16 智能    │           │     │
│ │   路由   │ │   选择   │ │   过滤     │           │     │
│ └──────────┘ └──────────┘ └────────────┘           │     │
├────────────────────────────────────────────────────┤     │
│ Phase 5  周度评级 + 收尾                            │     │
│ ┌──────────┐ ┌───────────┐                         │     │
│ │M17 评级  │ │M18 文件   │                         │     │
│ │   扫描   │ │   绑定   │                         │     │
│ └──────────┘ └───────────┘                         │     │
└──────────────────────────────────────────────────────┘     │
```

---

## 开发阶段与依赖关系

```mermaid
graph TD
    subgraph Phase1["Phase 1: 基础设施（第1-2周）"]
        M1[M1 配置管理] --> M3[M3 日志系统]
        M1 --> M7[M7 调度器框架]
        M2[M2 IBKR 网关] --> M4[M4 市场引擎]
        M2 --> M6[M6 扫描引擎]
    end

    subgraph Phase2["Phase 2: 监测核心（第3-4周）"]
        M4 --> M5[M5 缺口引擎]
        M6 --> M8[M8 级联分析器]
        M5 --> M6
        M18[M18 文件绑定] --> M6
        M8 --> M17[M17 周度评级]
    end

    subgraph Phase3["Phase 3: 新闻+表层AI（第5-6周）"]
        M9[M9 新闻获取] --> M10[M10 去噪管道]
        M10 --> M11[M11 表层AI分析]
        M11 --> M12[M12 PDF生成器]
    end

    subgraph Phase4["Phase 4: 深层分析（第7-8周）"]
        M13[M13 深层分析调度] --> M14[M14 模型路由]
        M13 --> M15[M15 交互选择]
        M14 --> M16[M16 智能过滤]
    end

    M1 --> M9
    M8 --> M11
    M11 --> M13
    M12 --> M13
    M6 --> M17

    style Phase1 fill:#e8f5e9,stroke:#4caf50
    style Phase2 fill:#e3f2fd,stroke:#2196f3
    style Phase3 fill:#fff3e0,stroke:#ff9800
    style Phase4 fill:#fce4ec,stroke:#e91e63
```

---

## M1 — 配置管理模块

| 属性 | 内容 |
|------|------|
| **文件** | `src/config/loader.py`、`src/config/schema.py` |
| **输入** | `config/settings.yaml`、`config/watchlists.yaml`、环境变量 |
| **输出** | 经过 Pydantic 校验的配置对象（`AppConfig`），供所有模块注入 |
| **依赖** | 无外部依赖 |
| **优先级** | P0 |

**功能清单：**

1. `settings.yaml` 加载与热加载（watchdog 监听文件变更，配置更新不重启）
2. `watchlists.yaml` 加载：每个 WL 含 `threshold_pct`（独立阈值）、`symbols`（标的列表）、`name`
3. Pydantic `BaseModel` 校验：所有必填字段类型检查，阈值范围检查（0.1% ~ 50%）
4. 环境变量读取：`GEMINI_API_KEY`、`DEEPSEEK_API_KEY`、`OPENAI_API_KEY`
5. 输出路径可配置性：`output.path`、`deep_analysis.output_path`、`deep_analysis.prompt_file`
6. 默认值回退：缺失非关键配置时使用合理默认值
7. 配置变更通知机制：通过事件总线（`Observable`）推送变更，各模块按需订阅

**自测标准：**
- [ ] YAML 文件修改后 3 秒内配置对象更新
- [ ] 非法 YAML 格式抛出明确错误并记录日志
- [ ] 阈值设置为负数时 Pydantic 校验拒绝
- [ ] 缺少必填字段时抛出包含字段名的清晰错误
- [ ] 环境变量为空时 API key 字段为 `None`，各模块自行处理

**`watchlists.yaml` 契约格式：**
```yaml
watchlists:
  - name: "SaaS"
    threshold_pct: 7.0
    symbols:
      - NOW
      - PLTR
      - ORCL
  - name: "Healthcare"
    threshold_pct: 2.5
    symbols:
      - JNJ
      - UNH
      - ABBV
```

---

## M2 — IBKR 网关模块

| 属性 | 内容 |
|------|------|
| **文件** | `src/ibkr/client.py`、`src/ibkr/models.py` |
| **输入** | IBKR TWS/IB Gateway 连接参数（host/port/clientId） |
| **输出** | `ib_insync.IB` 实例，提供行情订阅、Watchlist 获取、新闻订阅接口 |
| **依赖** | M1（配置） |
| **优先级** | P0 |

**功能清单：**

1. 连接生命周期管理：`connect()` / `disconnect()` / `is_connected()`
2. 自动重连：指数退避（1s → 2s → 4s → 8s → 16s → 30s cap），无限重试
3. 连接心跳：每 60s 验证一次连接状态
4. `get_watchlists()` → 返回所有 WL 名称及标的列表
5. `get_market_data(symbols)` → 批量获取指定标的的当日行情（Open / High / Low / Last / PrevClose / Volume）
6. `get_news(symbol)` → 获取单个标的的 IBKR 新闻流
7. `get_analyst_ratings(symbol)` → 获取分析师评级和目标价数据
8. 错误处理：连接超时 → 重连；限频（Rate Limit）→ 等待后重试；拒绝（Reject）→ 记录错误并跳过
9. 数据模型（`models.py`）：`MarketSnapshot`（Open/High/Low/Last/PrevClose/Volume）、`WatchlistData`、`NewsItem`、`RatingChange`

**自测标准：**
- [ ] 连接断开后 30s 内自动重连成功
- [ ] `get_watchlists()` 返回所有 WL 且含正确标的列表
- [ ] `get_market_data()` 批量查询 50 个标的在 5s 内返回
- [ ] TWS 未启动时 `connect()` 抛出 `ConnectionError` 含明确提示

---

## M3 — 日志系统

| 属性 | 内容 |
|------|------|
| **文件** | `src/utils/logger.py` |
| **输入** | 日志级别配置（`settings.yaml`） |
| **输出** | 统一日志接口，所有模块通过 `from src.utils.logger import logger` 调用 |
| **依赖** | M1（配置） |
| **优先级** | P1 |

**功能清单：**

1. 基于 loguru 封装：自动轮转（每天一个文件），保留 30 天
2. JSON 结构化格式输出（方便后续接入日志分析工具）
3. 统一日志级别：`TRACE` / `DEBUG` / `INFO` / `WARNING` / `ERROR`
4. 关键节点埋点：扫描开始/结束、级联判定结果、API 调用耗时、PDF 生成成功/失败
5. 错误日志含完整堆栈和上下文（ticker/WL/时间）

**自测标准：**
- [ ] 日志文件按日期命名，自动轮转
- [ ] JSON 格式可被 `jq` 解析
- [ ] 任何模块导入 `logger` 后直接使用，无需额外配置

---

## M4 — 市场时间引擎

| 属性 | 内容 |
|------|------|
| **文件** | `src/market/session.py` |
| **输入** | `markets.us.timezone` (America/New_York) |
| **输出** | `is_trading_day(date) → bool`、`next_session_time() → datetime` |
| **依赖** | M1（配置）、pytz、exchange_calendars |
| **优先级** | P0 |

**功能清单：**

1. 判断给定日期是否为 NYSE/NASDAQ 交易日（排除周末 + 美股假期）
2. DST 自动切换：冬令时/夏令时无需人工干预（pytz `America/New_York` 自动处理）
3. 返回下一个扫描时间点（10:00 ET / 16:00+ ET）
4. 提供 `current_et_time() → datetime` 获取当前美东时间

**自测标准：**
- [ ] 2026-07-04（独立日）返回 `is_trading_day = False`
- [ ] 3 月第二个周日 DST 切换后时间正确
- [ ] 周六/周日返回 `is_trading_day = False`

---

## M5 — 缺口过滤引擎

| 属性 | 内容 |
|------|------|
| **文件** | `src/market/gapper.py` |
| **输入** | `MarketSnapshot`（含 Open / PrevClose）+ `gap_indicator` 配置 |
| **输出** | `GapStatus` 枚举：`GAP_FILLED`（已回补）/ `GAP_DIRECTIONAL`（方向一致）/ `GAP_STAGNANT`（横盘跳过）/ `NO_GAP`（无缺口） |
| **依赖** | M1（配置） |
| **优先级** | P0 |

**功能清单：**

1. 计算缺口：`gap_pct = (Open - PrevClose) / PrevClose × 100%`
2. 无缺口（`abs(gap_pct) < threshold`）→ 返回 `NO_GAP`
3. 缺口已回补（当前价格回到前收盘价 ± `fill_ratio × gap_pct` 范围内）→ 返回 `GAP_FILLED`
4. 缺口方向与当前波动方向一致（向下跳空 + 继续下跌 / 向上跳空 + 继续上涨）→ 返回 `GAP_DIRECTIONAL`
5. 价格仍在缺口区域内横盘 → 返回 `GAP_STAGNANT`
6. 收盘扫描特殊规则：`GAP_STAGNANT` → 直接判定为有效阻力，不触发

**自测标准：**
- [ ] PrevClose=200, Open=195, Last=199 → 回补 → `GAP_FILLED`
- [ ] PrevClose=200, Open=195, Last=192 → 方向一致向下 → `GAP_DIRECTIONAL`
- [ ] PrevClose=200, Open=195, Last=196 → 仍横盘 → `GAP_STAGNANT`
- [ ] PrevClose=200, Open=199.5 → 阈值 1.5% → `NO_GAP`

---

## M6 — 扫描引擎

| 属性 | 内容 |
|------|------|
| **文件** | `src/scanner/monitor.py`、`src/scanner/threshold.py`、`src/scanner/dedup_daily.py` |
| **输入** | Watchlist 数据 + 行情快照 + `watchlists.yaml` 各 WL 阈值 |
| **输出** | `TriggeredStock` 列表（含 ticker / WL / 波动幅度 / 方向 / GapStatus） |
| **依赖** | M2（IBKR）、M4（市场）、M5（缺口）、M18（文件绑定）、M1（配置） |
| **优先级** | P0 |

**功能清单：**

1. **阈值比对（`threshold.py`）**：获取每个标的的波动 `delta_pct = (Last - PrevClose) / PrevClose × 100%`，与该标所属 WL 的 `threshold_pct` 比对
2. **两级串联过滤**：Step 1 缺口过滤（M5） → Step 2 专属阈值比对 → 均通过才标记为触发
3. **同日去重（`dedup_daily.py`）**：内存 `set` 结构，记录当日 10:00 已触发深层分析的 ticker；16:00+ 扫描时查表，命中则跳过该标的
4. **冷却机制**：同标的 30min 内不重复触发
5. **结果输出**：`TriggeredStock` 列表，含完整上下文（波动幅度、方向、缺口状态、所属 WL、是否 Class_A）

**自测标准：**
- [ ] SaaS WL 的 ORCL 波动 6.8% 不触发（<7%），Healthcare WL 的 JNJ 波动 2.6% 触发（>2.5%）
- [ ] 缺口 `GAP_STAGNANT` 的标的即使波动超阈值也不触发
- [ ] 16:00+ 扫描时，10:00 已触发深层分析的标的被正确跳过
- [ ] 去重表在次日调度器启动时清空

---

## M7 — 调度器

| 属性 | 内容 |
|------|------|
| **文件** | `src/main.py`（入口） |
| **输入** | APScheduler 配置 |
| **输出** | 定时触发扫描管线 |
| **依赖** | M1、M4、APScheduler |
| **优先级** | P0 |

**功能清单：**

1. 每日 10:00 ET 触发第 1 次扫描
2. 每日 16:00+ ET（收盘时）触发第 2 次扫描
3. 每周五 16:00 ET 触发周度评级扫描（M17）
4. 每日启动时清空同日去重表（M6）
5. `--dry-run` 模式：仅打印即将执行的计划，不实际调用 API
6. `--backfill YYYY-MM-DD` 模式：补充执行指定日期的历史扫描
7. Graceful Shutdown：收到 SIGTERM/SIGINT 时完成当前任务后退出
8. 任务队列 + 并发控制：防止 IBKR 和 LLM API 同时大量调用触发限频

**自测标准：**
- [ ] 非交易日不触发任何扫描
- [ ] DST 切换日（3月/11月）扫描时间正确
- [ ] `--dry-run` 模式下零 API 调用

---

## M8 — 级联分析器

| 属性 | 内容 |
|------|------|
| **文件** | `src/scanner/cascade.py` |
| **输入** | `TriggeredStock` 列表（来自 M6 扫描结果） |
| **输出** | `AnalysisMode` 枚举 + 对应标的/行业/WL 分组 |
| **依赖** | M1（级联阈值配置） |
| **优先级** | P0 |

**功能清单：**

1. 统计：每个 WL 的触发标的数量
2. **>=4 个 WL 各自 >=5 家触发** → `MACRO_MODE`：输出所有受影响的 WL 列表，调度 M11 宏观 Prompt
3. **单个 WL >=7 家触发** → `SECTOR_MODE`：输出该 WL 名称及标的列表，调度 M11 行业 Prompt
4. **低于阈值** → `STOCK_MODE`：逐标的输出，调度 M11 个股 Prompt
5. 跨 WL 无需去重（IBKR 保证每家公司仅属一个 WL）
6. 波动方向标记：向下（`delta_pct < 0`）标记 `direction = DOWN`

**自测标准：**
- [ ] 5 个 WL 各 6 家触发 → 输出 `MACRO_MODE`
- [ ] 2 个 WL 各 10 家触发 → 输出 `STOCK_MODE`（不满足 >=4 WL 条件）
- [ ] 1 个 WL 8 家触发 + 3 个 WL 各 2 家 → 输出 `SECTOR_MODE`

---

## M9 — 新闻获取

| 属性 | 内容 |
|------|------|
| **文件** | `src/news/fetcher.py`、`src/news/sources.py` |
| **输入** | ticker 或关键词 + 新闻源配置 |
| **输出** | `List[RawNewsItem]`（标题/URL/来源/发布时间/正文摘要） |
| **依赖** | M1（配置）、requests、bs4、feedparser、ib_insync |
| **优先级** | P0 |

**功能清单：**

1. 四个新闻源并行获取：IBKR News（ib_insync 原生）、NewsAPI.org（REST）、Yahoo RSS、Google RSS
2. `sources.py` 管理新闻源配置：每个源的优先级、超时、限频、降级顺序
3. 按模式切换关键词：宏观模式 → 搜索宏观关键词（Fed/CPI/tariff）；行业模式 → 搜索行业名称 + sector；个股模式 → 搜索 ticker
4. 超时处理：单源 10s 超时则跳过，不阻塞整体管线
5. 限频降级：主源 Rate Limit → 自动切备用源

**自测标准：**
- [ ] 并行获取 4 个源在 15s 内完成
- [ ] 单源超时不影响其他源的结果返回
- [ ] 搜索结果去重后的集合不含重复 URL

---

## M10 — 新闻去噪管道

| 属性 | 内容 |
|------|------|
| **文件** | `src/news/deduper.py` |
| **输入** | `List[RawNewsItem]`（来自 M9） |
| **输出** | `List[DedupedArticle]`（≤3 篇，按视角分类） |
| **依赖** | scikit-learn（TfidfVectorizer + cosine_similarity）、simhash-py |
| **优先级** | P0 |

**功能清单：**

1. **Stage 1 — URL 精确去重**：移除完全相同的 URL
2. **Stage 2 — SimHash 快速指纹去重**：Hamming distance ≤ 3 → 视为近似重复，保留最先出现的一篇
3. **Stage 3 — Cosine 语义精细比对**：对 SimHash 过滤后的结果做 TF-IDF → Cosine 相似度 → 相似度 >0.85 合并
4. **Stage 4 — 视角分类**：将剩余文章分为三类（宏观视角 / 行业视角 / 公司自身视角），每类最多保留 1 篇
5. **硬上限**：最终输出绝对不超过 3 篇（如果某类没有文章，则从其他类补足）
6. 所有去重操作记录日志（被去重的篇数、保留的篇数、视角分布）

**自测标准：**
- [ ] 100 条重复 PR 通稿（SimHash 相似）→ 输出 ≤1 条
- [ ] 3 条完全不同视角的文章 → 全部保留
- [ ] 输出绝对不超过 3 条

---

## M11 — 表层 AI 分析引擎

| 属性 | 内容 |
|------|------|
| **文件** | `src/analysis/analyzer.py`、`src/analysis/prompts_macro.py`、`src/analysis/prompts_sector.py`、`src/analysis/prompts_company.py` |
| **输入** | 级联模式 + 去噪后新闻（≤3 篇）+ 触发标的上下文 |
| **输出** | `AIReport`（结构化分析结果） |
| **依赖** | M10（新闻）、M8（级联模式）、OpenAI SDK |
| **优先级** | P0 |

**功能清单：**

1. 三套独立 Prompt 模板，按级联模式动态选择：
   - `prompts_macro.py`：分析宏观事件、影响范围、受影响 WL 列表、市场评估
   - `prompts_sector.py`：分析行业动态、连锁反应、标的群影响
   - `prompts_company.py`：三级根因分类（宏观/行业/公司自身）、原因分析、市场情绪、短期影响
2. 统一使用 `gpt-4o`（结构化输出稳定性好，速度快）
3. 输出结构化为 `AIReport` 数据类，方便 PDF 生成器消费
4. 重试机制：失败重试 3 次，指数退避；重试仍然失败则标记 `skip` 并写入重试队列
5. Token 用量记录到日志

**自测标准：**
- [ ] 宏观模式下单个分析在 30s 内返回
- [ ] 个股模式下 50 个标的的批量分析在 5min 内完成
- [ ] LLM 返回格式符合 `AIReport` Pydantic schema

---

## M12 — 双轨 PDF 生成系统 [v6.4 重构]

> v6.4 将 PDF 生成拆分为两条独立轨道，解决深层分析报告排版密度与 ReportLab 代码复杂度之间的矛盾。

### M12a — 表层 PDF 生成器（ReportLab）

| 属性 | 内容 |
|------|------|
| **文件** | `src/report/generator.py`、`src/report/styles.py` |
| **输入** | `AIReport` + 触发上下文（时间/标的/模式） |
| **输出** | PDF 文件 → `output/` 目录 |
| **依赖** | M1（输出路径配置）、ReportLab |
| **优先级** | P0 |

**功能清单：**
1. 四种固定模板：宏观事件报告、行业动态报告、个股异动报告、周度评级报告
2. **PDF 顶部快速摘要行**：`[宏观·关税政策] 触发 5/8 WL · 12 家公司异动 · 2026-06-13 10:00 ET`
3. 中文渲染（ReportLab + 中文字体注册）
4. 文件命名：`YYYY-MM-DD_HHmm_WatchlistName_Symbol_Alert.pdf`
5. 失败回退：保存 JSON 中间结果

### M12b — 深层 PDF 渲染器（Markdown → WeasyPrint）

| 属性 | 内容 |
|------|------|
| **文件** | `src/report/md_renderer.py`、`src/report/deep_report.css` |
| **输入** | LLM 结构化输出中的 `analysis_text`（Markdown 格式） |
| **输出** | 高排版密度 PDF → `Investor_opportunity/TICKER_DATE.pdf` |
| **依赖** | WeasyPrint、markdown (Python lib)、CSS 样式表 |
| **优先级** | P0 |

**功能清单：**
1. 接收 LLM 返回的 Markdown 分析文本
2. Markdown → HTML 转换（启用 tables、fenced_code、toc 扩展）
3. 套用 `deep_report.css` 样式表渲染：
   - 中英双语排版（CN font + EN font fallback）
   - 表格样式：斑马纹、边框、条件高亮（正值绿/负值红）
   - H1-H4 多级标题，自动生成目录
   - 专业术语双语标注样式（如 市盈率 (P/E Ratio)）
   - 页眉（TICKER + 日期）+ 页脚（页码）
4. WeasyPrint 渲染为 PDF（自动分页、字体嵌入）
5. 渲染失败回退：保存原始 Markdown + JSON 元数据，手动重试

**设计价值：**
LLM 天然擅长输出结构化 Markdown（表格、标题、列表），将排版自由度交给 LLM，系统只维护 CSS 样式表和渲染管道。ReportLab 仅用于模板固定的表层 PDF。

**自测标准：**
- [ ] Markdown 中 5 列表格在 PDF 中完整显示不分列
- [ ] 中文 + 英文术语混排不出现断字/重叠
- [ ] 条件高亮：正值显示绿色，负值显示红色
- [ ] 5 页以上内容自动分页且页眉页脚正确
- [ ] WeasyPrint 失败时 Markdown 原文件可手动打开查看

---

## M13 — 深层分析调度器

| 属性 | 内容 |
|------|------|
| **文件** | `src/deep_analysis/dispatcher.py` |
| **输入** | 宏观/行业模式确认 + 方向=DOWN + Class_A 匹配结果 + M11 生成的 PDF 路径 |
| **输出** | 调用 M14/M15/M16 完成深层分析管线 |
| **依赖** | M8（级联）、M12（PDF）、M18（文件绑定） |
| **优先级** | P0 |

**功能清单：**

1. 触发条件检查（四条件 AND）：宏观/行业模式 AND 方向向下 AND Class_A 有报告 AND 不在同日去重表
2. 提取匹配的 Class_A 标的，加载对应的深度调研报告（`.docx` 文件）
3. 构造提问：`"基于这份行业/宏观分析报告和公司的深度调研报告，请判断..."`（见文档 6.5 节）
4. 将 `analyst.txt` 作为 System Instructions 传递给 LLM
5. 调用 M14（模型路由）执行 LLM 请求
6. 结果传递给 M16（智能过滤）判断是否生成 PDF
7. 到达 M15 条件（>10 家）时暂停并触发交互式选择
8. 完成后更新同日去重表

**自测标准：**
- [ ] 上涨行情不触发深层分析
- [ ] Class_B/Class_C 的标的即使触发也不进入深层分析
- [ ] 同日去重表正确更新

---

## M14 — 模型路由与降级

| 属性 | 内容 |
|------|------|
| **文件** | `src/deep_analysis/model_client.py` |
| **输入** | `deep_analysis.model` 配置 + prompt + attachments |
| **输出** | LLM 响应文本 |
| **依赖** | Google Gemini SDK、DeepSeek SDK、M1（API keys） |
| **优先级** | P0 |

**功能清单：**

1. Gemini 模式：调用 Gemini API（如 `gemini-2.5-pro`），`google_search=True` 启用 Search Grounding
2. DeepSeek 模式：调用 `deepseek-chat`，启用内置 Web Search 工具
3. `analyst.txt` 作为 System Instructions 传递（两种模式通用）
4. **自动降级路径**：
   - DeepSeek 无搜索结果 → fallback Gemini
   - DeepSeek 超时/限频/不可用 → 重试 3 次 → fallback Gemini
   - Gemini 不可用 → fallback DeepSeek（双向）
5. 双模型均失败 → 记录错误日志 + 标记此标的深层分析失败
6. 重试策略：指数退避（1s/2s/4s），最多 3 次

**自测标准：**
- [ ] `model: gemini` 时调用 Gemini API 成功
- [ ] `model: deepseek` 时调用 DeepSeek API 成功
- [ ] DeepSeek 返回空搜索结果 → 自动切换到 Gemini
- [ ] 双模型均不可用时返回明确错误而非崩溃

---

## M15 — 交互式选择

| 属性 | 内容 |
|------|------|
| **文件** | `src/deep_analysis/interactive.py` |
| **输入** | 触发的 Class_A 标的列表（含波动幅度） |
| **输出** | 用户选中的标的列表（≤3 家） |
| **依赖** | 无（纯交互逻辑） |
| **优先级** | P1 |

**功能清单：**

1. 触发条件：深层分析管线中，符合条件的 Class_A 标的 > 10 家
2. 按波动幅度排序（绝对值降序），取 Top 7 展示
3. 展示信息：Ticker、波动幅度、所属 WL、所属 Class
4. 等待用户多选（最多 3 家，至少 1 家），支持命令行交互 + 可选 Web UI
5. 超时处理：15 分钟内无用户响应 → 自动选择波动最大的 3 家执行
6. 若触发标的 ≤ 7 家 → 跳过交互，自动全部执行

**自测标准：**
- [ ] 12 家触发 → 展示 Top 7 → 用户选 2 家 → 仅对 2 家执行深层分析
- [ ] 5 家触发 → 不展示交互 → 自动对 5 家执行
- [ ] 超时后自动选择 Top 3

---

## M16 — 智能报告过滤 [v6.4 重构：结构化输出判定]

| 属性 | 内容 |
|------|------|
| **文件** | `src/deep_analysis/report_filter.py` |
| **输入** | LLM 结构化 JSON 响应（含 `impact_level` / `should_generate_pdf` / `confidence`） |
| **输出** | `(should_generate_pdf: bool, pdf_path: str | None, reason: str, confidence_flag: str | None)` |
| **依赖** | M1（输出路径）、M12b（WeasyPrint 渲染） |
| **优先级** | P0（升级：从 P1 升为 P0——过滤逻辑错误会直接导致错过投资机会或保留无价值噪音） |

**功能清单：**

1. 读取 LLM 结构化输出 JSON，提取以下判定字段：
   - `impact_level`：`minor` / `moderate` / `major` / `fundamental`
   - `should_generate_pdf`：`true` / `false`（LLM 自主兜底开关）
   - `confidence`：`0.0 - 1.0`（LLM 自评置信度）

2. 判定矩阵：

   | 条件 | 判定 | 动作 |
   |------|------|------|
   | `should_generate_pdf == false` | LLM 自主判定不生成 | 不生成 PDF，仅记日志 |
   | `impact_level == "major"` | 影响重大 | 不生成 PDF，仅记日志 |
   | `impact_level == "fundamental"` | 基本面已变 | 不生成 PDF，仅记日志 |
   | `impact_level ∈ {minor, moderate}` AND `should_generate_pdf == true` | 影响可控 | 生成 PDF → Investor_opportunity/ |
   | `confidence < 0.5` | LLM 自评置信度低 | 生成 PDF 但顶部标注 "⚠ 低置信度" |

3. LLM 返回非 JSON 时的容错：正则提取 `{...}` → 重试 1 次 → 仍失败则 fallback 到备选模型
4. 所有判定结果写入日志（含 impact_level、confidence、是否生成 PDF）

**设计价值：**
v6.3 通过关键词匹配自然语言短语做判定，在边界模糊时完全不可靠。例如 LLM 说"短期影响有限，但需关注后续政策变化"——关键词匹配无法判断应生成 PDF 还是不生成。v6.4 将定性判断权交还给 LLM 本身——它分析了整篇报告 + 新闻 + 宏观背景，通过结构化字段显式表达判断，远比管道末端的字符串匹配可靠。

**自测标准：**
- [ ] `impact_level: "minor"` + `should_generate_pdf: true` → 生成 PDF
- [ ] `impact_level: "fundamental"` → 不生成 PDF，日志可查到完整分析
- [ ] `should_generate_pdf: false`（即使 impact_level=minor）→ 不生成 PDF
- [ ] LLM 返回非 JSON 格式 → 正则提取成功 → 正常判定
- [ ] LLM 返回非 JSON 且正则提取失败 → fallback 备选模型
- [ ] `confidence: 0.3` → 生成 PDF 顶部有低置信度标注

---

## M17 — 周度评级扫描器

| 属性 | 内容 |
|------|------|
| **文件** | `src/rating/scanner.py`、`src/rating/tracker.py` |
| **输入** | 所有 WL 标的 + `weekly_rating` 配置 |
| **输出** | `WeeklyRatingReport` PDF（仅含当周有变动的标的） |
| **依赖** | M2（IBKR 评级数据）、M11（AI 分析）、M12（PDF）、M1（配置） |
| **优先级** | P0 |

**功能清单：**

1. 每周五 16:00 ET 触发
2. 过滤条件：市值 >= $50B AND PE > 0（不扫描小市值和亏损公司）
3. 通过 IBKR 获取当周分析师评级和目标价变动数据（IBKR 原生提供，无需本地存储）
4. 仅处理**当周有实际变动**的标的（无变动跳过，不产生任何输出）
5. AI 分析总结变动理由
6. 生成 `Weekly_Rating_Report_YYYY-MM-DD.pdf`

**自测标准：**
- [ ] 市值 30B 的公司被过滤掉
- [ ] PE 为负的公司被过滤掉
- [ ] 当周无变动的公司不产生输出
- [ ] 非周五不触发

---

## M18 — 文件绑定器（Ticker 大小写熔断）

| 属性 | 内容 |
|------|------|
| **文件** | `src/options/binder.py` |
| **输入** | ticker + 目标文件夹路径（Class_A/B/C） |
| **输出** | 匹配到的 `.docx` 文件绝对路径，或 `None` |
| **依赖** | 无（纯文件系统操作） |
| **优先级** | P1 |

**功能清单：**

1. `find_report(ticker, folder)` → 在指定文件夹中查找 `TICKER_YYYY-MM-DD.docx`
2. ticker 强制 `.upper()` 标准化
3. 文件夹内所有 `.docx` 文件名也做 `.upper()` 处理后进行前缀匹配
4. 支持多份报告时取日期最新的
5. 匹配失败返回 `None` 并记录 WARNING 日志（不抛异常，不阻断管线）
6. 大小写不敏感匹配确保 Linux/Docker 环境下不会因 `lrcx` vs `LRCX` 而崩溃

**自测标准：**
- [ ] 文件 `lrcx_2026-06-01.docx` 能被 `find_report("LRCX")` 正确匹配
- [ ] 多份同 ticker 报告中返回日期最新的
- [ ] 没有匹配文件时返回 `None` 而非抛异常

---

## 开发顺序建议

```
Week 1:  M1(配置) → M3(日志)
         M1 + M2(IBKR网关) → M4(市场引擎)

Week 2:  M7(调度器框架)
         M18(文件绑定)

Week 3:  M5(缺口引擎) → M6(扫描引擎+同日去重)

Week 4:  M8(级联分析器)
         M17(周度评级)

Week 5:  M9(新闻获取) → M10(去噪管道)

Week 6:  M11(表层AI) → M12(PDF生成)

Week 7:  M14(模型路由) → M16(智能过滤)

Week 8:  M13(深层调度) → M15(交互选择)
         全管线集成测试
```

---

## 关键技术决策备忘

| 决策 | 理由 |
|------|------|
| 配置热加载用 watchdog 而非轮询 | 改动即时生效，经济周期切换阈值无需重启 |
| 同日去重用内存 set 而非数据库 | 当天有效，次日清空，无需持久化 |
| 评级变动不存本地历史 | IBKR 原生提供当周数据，减少维护代价 |
| DeepSeek 失败自动 fallback Gemini | DeepSeek 联网搜索稳定性不如 Gemini Search Grounding |
| 去噪管道四阶段（URL→SimHash→Cosine→视角分类） | 逐级精细化，平衡速度与精度 |
| 缺口过滤优先于阈值比对 | 缺口判断横盘跳过可避免大量无效 LLM 调用 |

