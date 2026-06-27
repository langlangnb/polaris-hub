# Polaris Hub

`Polaris Hub` 是一个面向 `sub2api / newapi` 运营场景的一体化管理后台。  
它把客户余额监控、上游倍率监控、告警中心、同步日志、号池监控与优先级调度整合到一个系统里，适合用于中转站日常巡检、客户运营和号池调度。

## 项目简介

在实际运营里，`sub2api / newapi` 往往会同时面临几类问题：

- 自有客户余额、消耗、充值记录分散，不容易统一判断风险
- 多个上游站点倍率变化频繁，人工盯盘成本高
- 上游登录态失效、同步失败、余额不足时，缺少集中提醒
- 自有号池账号状态、首 Token 表现、优先级与容量情况难以统一观察

`Polaris Hub` 的目标，就是把这些运营动作集中到一个控制台里完成。

## 核心能力

| 模块 | 当前能力 | 数据来源 |
| --- | --- | --- |
| 数据源管理 | 自有源/上游源统一接入、自动登录、手动 `token/session`、余额缓存回显、最近错误展示 | `sub2api / newapi API` |
| 客户管理 | 客户列表、详情、余额历史、消费趋势、健康状态、手动标签与规则标签 | 自有站点管理员 API |
| 倍率监控 | 分组倍率当前值、历史差异、平台识别、重点关注、变化高亮 | 上游 `sub2api / newapi` |
| 告警中心 | 客户余额告警、上游余额告警、倍率变化告警、同步失败告警、号池异常告警 | 系统规则引擎 |
| 号池监控与调度 | 账号状态、倍率、优先级、首 Token 排行、调度事件、倍率绑定 | 远端 `sub2api PostgreSQL` |

## 主要特性

### 数据源管理

- 支持接入自有客户源和多个上游源
- 支持 `sub2api` 与 `newapi`
- 支持账号密码自动登录
- 支持手动填写 `token / session` 作为补充方式
- 支持实时余额拉取、缓存回显、最近错误展示
- 支持静默刷新和同步状态记录

### 客户管理

- 同步客户列表、余额、消费、余额历史
- 客户列表分页、筛选、排序、健康状态展示
- 近 3 天平均消耗预测与余额健康判断
- 客户详情页按 Tab 并发/懒加载数据
- 标签体系、手动标签、规则标签

### 倍率监控

- 多上游分组倍率统一展示
- 自动识别 `Claude / GPT / Gemini / DeepSeek`
- 支持重点关注分组
- 展示倍率变化、下架、重上架、状态变化
- 支持历史差异查看
- 支持后端异步持续同步，页面优先展示缓存数据

### 告警中心

- 统一展示客户余额、上游余额、倍率变化、同步失败、号池异常
- 支持快捷筛选、状态处理、重发、详情查看
- 支持上游余额低于阈值告警
- 支持站内提醒与通用 Webhook
- 支持批量告警和语音播报能力

### 号池监控与调度

- 直连远端 `sub2api PostgreSQL`
- 展示账号状态、倍率、优先级、分组、成本、首 Token 指标
- 支持最近窗口内的首 Token 排行
- 支持基于权重和表现的优先级调整
- 支持调度事件记录、排行展示、策略管理
- 支持上游倍率与号池账号倍率绑定

## 页面一览

前端当前主要页面包括：

- 登录页
- 仪表盘
- 数据源管理
- 客户列表
- 客户详情
- 标签规则
- 告警中心
- 倍率监控
- 号池总览
- 号池账号
- 首 Token 排行
- 调度事件
- 同步日志

## 技术栈

### 后端

- FastAPI
- SQLAlchemy 2
- Alembic
- APScheduler
- PostgreSQL / SQLite
- HTTPX

### 前端

- Vue 3
- Vite
- Element Plus
- Pinia
- ECharts

## 系统结构

```mermaid
flowchart LR
    A["自有 sub2api"] --> D["Polaris Hub Backend"]
    B["上游 sub2api / newapi"] --> D
    C["远端号池 PostgreSQL"] --> D
    D --> E["本地缓存 / 业务数据库"]
    D --> F["告警中心 / Webhook / 语音播报"]
    D --> G["Vue 3 控制台"]
```

## 目录结构

```text
.
├─ backend/        后端服务、调度任务、模型、采集器、鉴权与规则引擎
├─ frontend/       前端页面、组件、API 封装、路由、全局样式
├─ tests/          后端测试
├─ docs/           中文计划文档与设计说明
├─ docker-compose.yml
├─ .env.example
└─ README.md
```

## 主要后端模块

- `backend/app/api/routes/`
  - 提供认证、数据源、客户、倍率、告警、号池、同步日志等接口
- `backend/app/jobs/`
  - 提供客户同步、倍率同步、余额同步、号池调度等定时任务
- `backend/app/services/auth/`
  - 处理 `sub2api / newapi` 自动登录与登录态刷新
- `backend/app/services/collectors/`
  - 负责客户、倍率、上游余额等数据采集
- `backend/app/services/rules/`
  - 负责标签规则和告警规则执行
- `backend/app/services/pool_*`
  - 负责号池数据库读取、指标计算、排行和调度逻辑

## 快速开始

### 环境要求

- Python `3.12+`
- Node.js
- Docker / Docker Compose（可选，用于快速启动 PostgreSQL 和整套服务）

### 1. 准备环境变量

```powershell
copy .env.example .env
```

请在启动前修改 `.env` 中的关键配置，至少包括：

- `ADMIN_USERNAME`
- `ADMIN_PASSWORD`
- `SECRET_KEY`
- `ENCRYPTION_KEY`
- `DATABASE_URL`

### 2. 启动 PostgreSQL

```powershell
docker compose up -d postgres
```

### 3. 启动后端

```powershell
cd backend
pip install -e .[dev]
alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 4. 启动前端

```powershell
cd frontend
npm install
npm run dev
```

默认访问地址：

- 前端：[http://localhost:5173](http://localhost:5173)
- 后端 API：[http://localhost:8000/api](http://localhost:8000/api)
- 健康检查：[http://localhost:8000/health](http://localhost:8000/health)

## 使用 Docker 启动

```powershell
docker compose up -d
```

当前 `docker-compose.yml` 会启动：

- `postgres`
- `backend`
- `frontend`

其中：

- 后端容器会自动执行 `alembic upgrade head`
- 前端容器会启动 Vite 开发服务

## 常用命令

### 前端

```powershell
cd frontend
npm run dev
npm run build
```

### 后端

```powershell
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8000
pytest
```

## 配置说明

根目录 `.env.example` 中提供了基础配置项：

| 变量 | 说明 |
| --- | --- |
| `APP_NAME` / `APP_VERSION` | 应用名称与版本 |
| `API_PREFIX` | 后端 API 前缀 |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | 本系统管理员账号 |
| `SECRET_KEY` | 登录签名密钥 |
| `ENCRYPTION_KEY` | 远端凭证加密密钥 |
| `DATABASE_URL` | 本地业务数据库连接串 |
| `CORS_ORIGINS` | 允许访问的前端地址 |
| `TIMEZONE` | 系统时区 |
| `WEBHOOK_TIMEOUT_SECONDS` | Webhook 超时 |
| `VITE_API_BASE_URL` | 前端请求的 API 基础地址 |

建议：

- 本地开发使用单独的 `.env`
- 不要把真实站点密码、数据库密码、`token / session / cookie` 提交到仓库
- 对外公开仓库时，`.env.example` 仅保留占位示例

## 测试与验证

当前仓库已包含后端测试目录：

- `tests/backend/`

可按需运行：

```powershell
cd backend
pytest
```

前端构建验证：

```powershell
cd frontend
npm run build
```

## 安全说明

以下内容不应上传到公开仓库：

- `.env`
- `frontend/.env`
- `*.db`
- `*.db-shm`
- `*.db-wal`
- `node_modules/`
- `frontend/dist/`
- `backend/runtime/`
- 各类日志文件
- 任何真实 `token / session / cookie / 数据库密码`

当前仓库的 `.gitignore` 已忽略本地数据库和环境变量文件，但仍建议在公开前再次检查：

- 是否误提交调试脚本中的真实地址或凭证
- 是否把运行期 SQLite 数据库带入 Git 历史
- 是否在截图、README、文档中暴露真实站点信息

## 适用场景

这个项目适合以下场景：

- 运营自己的 `sub2api` 客户池
- 同时接入多个上游站点，集中监控倍率与余额
- 对客户做余额预警、标签分类、同步告警
- 监控自有号池质量、首 Token 表现和优先级调度

## 项目状态

当前项目已经具备可运行的后台原型，并持续向“统一运营控制台”方向演进。  
重点建设方向包括：

- 后端异步持续同步
- 倍率与余额实时化体验
- 号池调度策略与权重体系
- 更统一的暗色科技风控制台 UI

如果你正在做 `sub2api / newapi` 运营后台整合，这个项目可以作为一套可继续扩展的基础骨架。
