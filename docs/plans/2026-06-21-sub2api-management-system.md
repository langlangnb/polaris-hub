# Sub2API 管理系统实施计划

> **给后续实现者：** 按本文档直接实现即可，不需要再补设计决策。

**目标：** 构建一个管理系统，从自有 `sub2api` 站点读取客户数据，自动登录多个外部 `sub2api/newapi` 上游站点同步分组倍率，对客户进行分类并触发余额与同步提醒。

**架构：** 采用单体后台架构，后端使用 `FastAPI + PostgreSQL + APScheduler`，前端使用 `Vue 3 + Element Plus`。后端负责统一不同站点的登录方式与数据结构，归一化后再执行标签规则与提醒规则。

**技术栈：** Python 3.12、FastAPI、SQLAlchemy 2、Alembic、httpx、APScheduler、PostgreSQL 16、Vue 3、Vite、Element Plus、Pinia、Vue Router、ECharts、Docker Compose。

---

## 已确认范围

- 客户数据源：自有 `sub2api` 站点，使用管理员账号登录后的 bearer token。
- 上游倍率数据源：多个外部 `sub2api` 或 `newapi` 站点。
- 上游接入流程：填写 `base_url + 平台类型 + 账号密码`，系统自动登录、保存登录态、后续自动续期。
- 客户标签：支持手动标签与自动规则标签，包含 `大客户`、`小客户`、`中转站客户`、`充值多`、`消费多`。
- 提醒方式：第一版只做站内告警中心与通用 Webhook。
- 倍率监控：拉取当前分组倍率、保存历史、展示变更。

## 接口映射

### 自有 Sub2API 客户接口

- `GET /api/v1/admin/users`
  - 数据路径：`data.items[]`
  - 已确认字段：`id`、`email`、`username`、`role`、`status`、`balance`、`allowed_groups`、`total_recharged`、`last_active_at`、`last_used_at`、`current_concurrency`、`concurrency`
- `POST /api/v1/admin/dashboard/users-usage`
  - 数据路径：`data.stats.{user_id}`
  - 已确认字段：`today_actual_cost`、`total_actual_cost`、`by_platform[]`
- `GET /api/v1/admin/users/{id}/balance-history`
  - 数据路径：`data.items[]`
  - 已确认字段：`id`、`code`、`type`、`value`、`status`、`used_by`、`used_at`、`created_at`、`notes`
  - 汇总字段：`data.total_recharged`

### 外部 Sub2API 倍率接口

- `GET /api/v1/groups/available`
  - 数据路径：`data[]`
  - 已确认字段：`id`、`name`、`description`、`platform`、`rate_multiplier`、`status`、`updated_at`

### 外部 NewAPI 倍率接口

- `GET /api/user/self/groups`
  - 响应结构：`{ success, message, data }`
  - `data` 为对象，key 为分组名
  - 每个分组对象含 `desc` 与 `ratio`

## 核心设计

- 后端按 `data_sources + source_credentials` 管理数据源与登录态。
- 自有站点同步客户、消费、余额历史；外部站点同步分组倍率。
- 所有远端响应统一归一化后入库。
- 标签引擎基于最新快照计算自动标签。
- 提醒引擎基于规则生成告警事件，并通过站内或 Webhook 发送。

## 开发顺序

1. 中文计划文档与项目骨架
2. 数据库模型与迁移
3. 数据源管理与自动登录
4. 客户同步与倍率同步
5. 标签规则与提醒引擎
6. 前端页面
7. 调度、部署与 README

