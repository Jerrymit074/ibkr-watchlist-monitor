# IBKR Watchlist Monitor — 需求更新：基础设施迁移

> TWS API → Client Portal Web API  
> 版本：v1.0 | 日期：2026-06-14 | 状态：已实施

---

## 1. 概述

本文档记录了 IBKR Watchlist Monitor 项目从旧版 TWS（Trader Workstation）Socket API 迁移至新版 Client Portal Web API 的基础设施变更。迁移的根本原因是 TWS API 无法以编程方式读取观察列表（Watchlist）数据。新架构使用 Client Portal Gateway（基于 Java 的中间件，通过 REST/HTTPS 接口暴露 IBKR 功能），实现了可靠的观察列表读取、行情数据获取、新闻聚合和分析师评级查询。

---

## 2. 问题陈述：为什么放弃 TWS API

### 2.1 无观察列表 API

TWS Socket API（`ib_insync`）不提供任何读取 IBKR 观察列表的编程接口。观察列表数据存储在 TWS 本地，Socket 协议无法访问。曾尝试使用 `accountSummary()`、`managedAccounts()` 以及各种未文档化的内部方法，均无法返回观察列表数据。这对于项目的核心需求来说是不可接受的阻塞问题。

### 2.2 连接脆弱性

TWS Socket 连接要求 TWS 桌面应用程序持续运行。任何重启、自动登出或网络中断都会断开连接，需要指数退避重连。

### 2.3 行情数据限频

`reqMktData()` 每次只能请求单个标的，受到 IBKR 严格的行情数据线路数限制。批量扫描 300+ 只标的会触发节奏违规（pacing violations），使可靠的批量数据获取变得不可行。

---

## 3. 新架构：Client Portal Web API

### 3.1 三层架构

| 层级 | 组件 | 技术 | 职责 |
|------|------|------|------|
| 客户端 | Python 应用程序 | Python 3.12 + requests | REST 调用、JSON 解析 |
| 网关 | Client Portal Gateway | Java 8+ (JRE) | REST 到 IBKR 协议桥接 |
| 后端 | IBKR 服务器 | IBKR 基础设施 | 交易执行、行情数据 |

### 3.2 关键 API 接口

- `GET /iserver/watchlists` — 列出所有用户观察列表
- `GET /iserver/watchlist?id={id}` — 获取指定观察列表中的标的（查询参数）
- `GET /iserver/auth/status` — 检查认证状态
- `POST /iserver/marketdata/snapshot` — 批量行情数据（基于 conid）
- `GET /iserver/news` — 按标的获取新闻标题
- `POST /iserver/secdef/search` — 标的到 conid 解析

---

## 4. Client Portal Gateway 安装指南

### 4.1 前置条件

- Java 运行环境（JRE）8 或更高版本。测试环境：Eclipse Adoptium JDK 17.0.19
- IBKR 账户（含 TWS/IB Gateway 凭据）
- Windows/macOS/Linux，需能访问 localhost

### 4.2 下载与安装

Client Portal Gateway 从 IBKR CPWebAPI 快速入门页面下载。下载后得到一个 zip 压缩包，包含 Gateway Java 应用程序和配置文件。解压到本地目录（例如 `C:\Users\ROG\Desktop\Client\`）。

### 4.3 启动 Gateway

进入 Gateway 目录并运行：

```
bin\run.bat root\conf.yaml
```

Gateway 将在 `https://localhost:5000` 启动，使用自签名 TLS 证书。打开浏览器访问 `https://localhost:5000` 并用 IBKR 凭据登录。成功登录后页面显示：`Client login succeeds`。

### 4.4 桌面快捷方式

桌面上创建了便捷批处理文件 `IBKR_Gateway.bat`，可自动启动 Gateway 并在默认浏览器中打开登录页面。

---

## 5. Gateway 连接问题与解决方案

### 5.1 Java 未找到

- **现象**：`java is not recognized as an internal or external command`
- **根因**：未安装 Java JRE/JDK 或未添加到系统 PATH
- **解决**：安装 Eclipse Adoptium JDK 17.0.19 到 `C:\Users\ROG\AppData\Local\Programs\Eclipse Adoptium\jdk-17.0.19.10-hotspot\` 并添加到系统 PATH

### 5.2 curl 连接被拒（端口 5000）

- **现象**：`curl: (7) Failed to connect to localhost port 5000`，但浏览器访问 `https://localhost:5000` 显示 `Client login succeeds`
- **根因**：Windows 的 `curl.exe` 和 Python `requests` 库默认拒绝 Gateway 的自签名 TLS 证书。浏览器会提示用户接受证书
- **解决**：Python 客户端所有请求使用 `verify=False` + `urllib3.disable_warnings()`。仍使用 HTTPS 进行传输安全，仅跳过证书验证

### 5.3 重启后认证失败

- **现象**：Gateway 重启后 Python 客户端报告认证失败，尽管浏览器显示活跃会话
- **根因**：Gateway 的会话 Cookie 与浏览器会话绑定，重启后会失效
- **解决**：Gateway 重启后通过浏览器在 `https://localhost:5000` 重新登录。Python 客户端在操作前调用 `/iserver/auth/status` 确认状态

### 5.4 HTTP vs HTTPS 模式混淆

Gateway 可按 `conf.yaml` 配置以 HTTP 或 HTTPS 模式运行。客户端协议与 Gateway 配置不匹配会导致重定向循环或连接失败。当前配置使用 HTTPS 模式（端口 5000）及自签名证书。Python 客户端始终通过 `https://localhost:5000/v1/api` 连接。

---

## 6. 代码迁移：关键变更

### 6.1 `src/ibkr/client.py` — 完全重写

- 移除 `ib_insync` 依赖（`IB`、`Stock`、`MarketOrder`、`util`）
- 将 Socket 生命周期（`IB().connect()`）替换为 `requests.Session` HTTP 生命周期
- 所有请求添加 `verify=False` + `urllib3.disable_warnings()`（自签名证书）
- 基础 URL 从 `http://...:7497`（TWS Socket）改为 `https://...:5000/v1/api`（Gateway REST）
- 新增 `_resolve_conids()`：通过 `POST /iserver/secdef/search` 实现 symbol 到 conid 解析
- 新增 `_fetch_watchlist_symbols()`：通过 `GET /iserver/watchlist?id=XXX` 读取标的
- 修复 `get_watchlists()` 接口：`/iserver/watchlists`（之前错误使用了 `/iserver/account/watchlists`）
- 修复响应解析：`data["data"]["user_lists"]`（之前查找 `data.watchlists`）
- 修复观察列表详情：查询参数 `?id=XXX`（之前使用了路径 `/{account_id}/watchlist/{id}`）
- Gateway 不可用时回退：使用 `config/watchlists.yaml`
- 备份保留：`src/ibkr/client_ibinsync_backup.py`

### 6.2 `src/utils/logger.py` — 权限容错

文件处理器使用 `try/except PermissionError` 包裹。在日志目录不可写的受限环境中，仅使用控制台输出以防止导入时崩溃。

### 6.3 `config/settings.yaml` — 新增配置块

- `deep_analysis`：模型选择（gemini/deepseek）、输出路径、提示词文件、结构化输出
- `weekly_rating`：最小市值 500 亿、仅正 PE、仅变动
- `binder`：文件名匹配的大小写标准化

### 6.4 新增模块

- `src/news/deduper.py` — 四阶段去重（标题哈希、Jaccard、Cosine、SimHash）
- `src/news/fetcher.py` — 并行新闻获取（IBKR + NewsAPI + Yahoo RSS + Google RSS）
- `src/news/sources.py` — RSS 源定义
- `src/deep_analysis/` — 调度器、交互式选择、模型客户端、报告过滤器
- `src/rating/tracker.py` — 分析师评级变动追踪
- `src/scanner/cascade.py` — 宏观/行业/个股级联分类
- `src/scanner/dedup_daily.py` — 同日上下午去重

---

## 7. 验证结果

### 7.1 Gateway 连通性

- Gateway 通过 `bin\run.bat root\conf.yaml` 无错误启动
- 浏览器在 `https://localhost:5000` 登录显示 `Client login succeeds`
- Python `IBKRClient().connect()` 返回 `True`
- `/iserver/auth/status` 返回 `{"authenticated": true}`

### 7.2 观察列表读取

- `/iserver/watchlists` 返回 17 个用户观察列表
- `/iserver/watchlist?id=100` 返回 `Hightechnology` 的 45 个标的
- `_fetch_watchlist_symbols('100')` 返回：NVDA、AMD、INTC、AVGO、TXN、TSM、QCOM、ASML、GFS、SMCI 等

### 7.3 演习模式

- `python run.py --dry-run` 列出全部 17 个观察列表及正确的标的数量（约 327 个）
- 调度计划验证：周一至周五 10:00/16:00 ET + 周五周度评级扫描

### 7.4 工作配置

| 参数 | 值 |
|------|-----|
| Gateway 主机 | localhost |
| Gateway 端口 | 5000 |
| 协议 | HTTPS（自签名证书） |
| Java 版本 | JDK 17.0.19 (Eclipse Adoptium) |
| Python 版本 | 3.12 |
| 账户 ID | U15338983 |
| 观察列表总数 | 17 |
| 标的总数 | ~327 |

---

## 8. 已知限制与后续工作

### 8.1 当前限制

- 自签名 TLS 证书要求所有 HTTP 请求使用 `verify=False`
- Gateway 会话在不活跃后会过期；长时间运行的守护进程需要保活机制
- Java 依赖相比纯 Python 的 TWS 方案增加了基础设施要求
- REST 接口存在速率限制（通过批量快照 POST 缓解）

### 8.2 后续增强

- 从 Python 自动启动/停止 Gateway 进程
- 通过周期性 `/iserver/auth/status` ping 实现会话保活
- 证书固定或系统信任存储集成
- 探索 IBKR OAuth 认证方案（如果/当可用）