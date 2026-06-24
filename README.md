# Polaris Hub

`Polaris Hub` 是一个面向 `sub2api / newapi` 运营场景的统一管理后台。  
它把客户余额监控、上游倍率监控、数据源自动登录、告警中心、同步日志、号池账号监控与调度能力整合到一个系统里，适合做中转站日常运营和巡检。

## 项目定位

这个项目主要解决几类问题：

- 统一管理自己的 `sub2api` 客户数据
- 接入多个外部 `sub2api / newapi` 上游并自动获取分组倍率
- 对客户做标签分类、余额预警、同步异常提醒
- 对上游倍率变化、上游余额不足做集中监控
- 对自有号池账号做监控、排行、优先级调度与事件记录

## 当前功能

### 1. 数据源管理

- 支持自有客户源和多个上游源
- 支持 `sub2api` 与 `newapi`
- 支持账号密码自动登录
- 支持手动填写 token / session 作为补充方式
- 支持实时余额读取、缓存回显、最近错误展示

### 2. 客户管理

- 同步客户列表、余额、消费、余额历史
- 客户标签体系
- 健康状态判断
- 余额不足、预测不足等告警能力

### 3. 倍率监控

- 多上游分组倍率集中展示
- 自动识别 `Claude / GPT / Gemini / DeepSeek`
- 支持重点关注分组
- 支持倍率变化、下架、重上架、状态变化展示
- 支持历史差异查看

### 4. 告警中心

- 统一展示客户余额、上游余额、倍率变化、同步失败、号池异常
- 支持快捷筛选
- 支持处理、重发、查看详细 payload
- 支持上游余额低于阈值告警

### 5. 号池监控与调度

- 直连远端 `sub2api PostgreSQL`
- 展示账号状态、倍率、优先级、分组、成本、首 token 指标
- 支持基于权重和表现的优先级调整
- 支持事件记录与排行展示

## 技术栈

### 后端

- FastAPI
- SQLAlchemy
- Alembic
- APScheduler
- PostgreSQL / SQLite

### 前端

- Vue 3
- Vite
- Element Plus
- Pinia
- ECharts

## 目录结构

```text
.
├─ backend/        后端服务、模型、调度、采集器
├─ frontend/       前端页面、API 封装、样式与组件
├─ docs/           中文计划文档与设计说明
├─ tests/          后端测试
├─ docker-compose.yml
├─ .env.example
└─ README.md
```

## 本地启动

### 1. 准备环境变量

```powershell
copy .env.example .env
```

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
- 后端健康检查：[http://localhost:8000/health](http://localhost:8000/health)

## Docker 启动

```powershell
docker compose up -d
```

## 建议上传到 GitHub 的文件

建议上传这些内容：

- `backend/`
- `frontend/`
- `docs/`
- `tests/`
- `docker-compose.yml`
- `.env.example`
- `.gitignore`
- `README.md`

## 不建议上传到 GitHub 的文件

这些文件或目录建议不要传：

- `.env`
- `node_modules/`
- `frontend/dist/`
- `.playwright-cli/`
- `.pytest_cache/`
- `*.db`
- `*.db-shm`
- `*.db-wal`
- `backend/runtime/`
- 各类日志文件
- 任何真实 token、session、cookie、数据库密码

这些规则我已经帮你写进了根目录 [`.gitignore`](C:\Users\langlang.LANGLANG的电脑\Documents\sub2api管理系统\.gitignore)。

## 推荐的 GitHub 仓库名

我建议你用这个名字：

`polaris-hub`

原因：

- 比“sub2api管理系统”更适合公开仓库命名
- 比较像正式产品名
- 后续即使不只管理 `sub2api`，名字也不局限

如果你更想保留业务属性，也可以用这两个备选：

- `sub2api-ops-center`
- `sub2api-control-hub`

我当前默认推荐：

`Polaris Hub`

## 后续建议

如果你准备上传 GitHub，下一步我建议继续做两件事：

1. 清理并统一所有乱码/编码异常的中文文案
2. 帮你生成第一版开源仓库首页截图文案和发布说明

如果你要，我下一步可以直接继续帮你：

- 检查哪些文件还不适合上传
- 生成首个 `.git add` / `git commit` / `git remote add` / `git push` 命令
- 再把 `README` 补一版“部署说明 + 页面截图占位 + 功能路线图”
