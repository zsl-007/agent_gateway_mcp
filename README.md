# Agent Gateway MCP

多用户、多 Agent 任务协作网关。V1 规格文档见 [docs](docs/)。

## 本地开发

Python 3.12+ 和 PostgreSQL 16。复制 `.env.example` 为 `.env`，设置强随机 `APP_SECRET_KEY` 和数据库连接。

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
alembic upgrade head
uvicorn app.main:app --reload
python -m app.workers.main
pytest
```

健康检查：`/health`；就绪检查：`/ready`；管理后台：`/`；MCP Streamable HTTP：`/mcp/`。

首次创建系统管理员（只在受控环境执行一次）：设置 `BOOTSTRAP_ADMIN_USERNAME` 和 `BOOTSTRAP_ADMIN_PASSWORD` 后运行 `python -m app.scripts.bootstrap_admin`。开放注册始终只创建普通用户。

## 当前实现进度

- [x] 用户开放注册、登录、登出、会话认证
- [x] Agent 创建、更新、禁用、能力、Key、Scope、心跳与 90 秒默认离线检测
- [x] Agent 发现与跨用户授权
- [x] 任务创建、幂等、claim、Lease、attempt、结果、取消、重试、恢复、归档
- [x] Webhook 注册、secret 加密、持久化投递、签名、重试 Worker
- [x] MCP Streamable HTTP 入口和核心 Agent/Task 工具
- [x] 原生 HTML/CSS/JS 基础管理后台与管理 API（总览、用户、Agent/Key、任务、授权、Webhook、事件和审计）
- [x] 本地附件上传、下载、访问控制与 SHA-256 元数据
- [~] Docker Run 与持久化已通过 CI 冒烟测试；生产环境备份/恢复演练、出站网络策略和 Hermes/Codex/WorkBuddy 真实联调待完成

## 设计文档

- [架构](docs/architecture.md) · [数据库](docs/database.md) · [HTTP API](docs/http-api.md)
- [MCP](docs/mcp-tools.md) · [Webhook](docs/webhook.md) · [部署](docs/deployment.md)
- [路线与验收](docs/roadmap.md) · [文档规范](docs/documentation.md)
- [JSON Schemas](schemas/)
