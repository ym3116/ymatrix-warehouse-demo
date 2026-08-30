# YMatrix 数仓端到端 Demo

## 1. 项目目标：数仓端到端 Demo

本项目实现一个轻量、可复现的电商数仓端到端流程：

```text
SQLite 业务库 → YMatrix ODS → DWD → DWS → ADS → 静态 HTML 看板
```

项目会生成电商测试数据，将其同步到 YMatrix，完成数据清洗、汇总和报表加工，并输出每日 GMV、每日订单数、商品销售 Top 10、用户复购率和品类销售占比五个业务指标。

## 2. 使用步骤

### 环境依赖

- Python 3.10+
- Make
- 已安装并启动的 YMatrix
- 可连接 YMatrix 的数据库账号，且拥有目标数据库的 `CREATE` 权限

项目使用 Python `.venv` 管理依赖，不需要 Docker、Conda、Node.js 或额外 Web 框架。

### 配置

复制环境变量模板：

```bash
cp .env.example .env
```

编辑 `.env`，填写自己的 YMatrix 连接信息：

```dotenv
SQLITE_DB_PATH=data/ecommerce_demo.db

YMATRIX_HOST=your-ymatrix-host
YMATRIX_PORT=5432
YMATRIX_DATABASE=ecommerce_dw
YMATRIX_USER=ecommerce_sync
YMATRIX_PASSWORD=your-ymatrix-password
```

以下配置通常保持默认即可：

```dotenv
YMATRIX_SSLMODE=prefer
YMATRIX_CONNECT_TIMEOUT=10
YMATRIX_SCHEMA=ods
YMATRIX_DWD_SCHEMA=dwd
YMATRIX_DWS_SCHEMA=dws
YMATRIX_ADS_SCHEMA=ads
```

`.env` 已被 Git 忽略，不会提交数据库密码。

### 一键运行

```bash
make demo
```

该命令会依次：

```text
创建 Python 环境
→ 生成 SQLite 业务数据库
→ 同步到 YMatrix ODS
→ 验证同步结果
→ 构建 DWD、DWS、ADS
→ 验证业务指标
→ 生成静态 HTML 看板
```

### 分步骤运行

可以使用 `make help` 查看可用命令：

| 命令 | 作用 |
|---|---|
| `make setup` | 创建 `.venv` 并安装 Python 依赖 |
| `make generate` | 重新生成 `data/ecommerce_demo.db` |
| `make doctor` | 检查配置、数据源、YMatrix 连接和权限 |
| `make init` | 创建空的 ODS Schema 和五张表 |
| `make sync` | 将 SQLite 数据全量同步到 ODS |
| `make verify` | 对比 SQLite 与 ODS 的行数、主键和关联关系 |
| `make warehouse` | 构建 DWD、DWS 和 ADS |
| `make warehouse-verify` | 对账各层数据和五个业务指标 |
| `make report` | 根据 ADS 生成离线 HTML 看板 |
| `make web` | 在 `http://localhost:8000` 展示看板 |
| `make demo` | 从 SQLite 到看板的完整流程 |

### 查看结果

直接打开：

```text
results/dashboard.html
```

或者运行：

```bash
make web
```

然后访问：

```text
http://localhost:8000
```

查看结束后按 `Ctrl+C` 停止本地服务。

## 3. 示例输出

默认配置运行成功后会看到类似输出：

```text
[OK] Synchronized rows: users=306, products=112, orders=2011,
     order_items=5040, payments=2159

[OK] dwd.order_detail: 2011 rows
[OK] dwd.order_item_detail: 5040 rows
[OK] ads.product_sales_top10: 10 rows
[OK] ads.category_sales_share: 6 rows
[OK] DWD, DWS, and ADS committed atomically

[OK] DWD order and item GMV: 5138296.17
[OK] ADS daily order count: 1448
[OK] ADS repeat rate: 96.0396
[OK] Warehouse layers and five business metrics are consistent

[OK] Offline dashboard generated: results/dashboard.html
```

## 4. 已知限制

- 数据源是自动生成的 SQLite 电商测试库，不是真实生产业务系统。
- 当前使用全量刷新，不支持增量同步或 CDC；同步和分层构建会清空并重建本项目对应表的数据。
- YMatrix 必须提前安装并允许客户端连接，本项目不负责安装数据库、创建服务器或配置防火墙。
- GMV 只统计状态为 `PAID` 且存在 `SUCCESS` 支付的订单，不同业务场景可能采用不同口径。
- HTML 看板是静态快照；数据更新后需要重新运行 `make report`。
- `make web` 只监听本机 `127.0.0.1`，不提供公网部署、登录认证或多用户访问。
