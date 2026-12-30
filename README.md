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

健康检查：`/health`；就绪检查：`/ready`；API 文档：`/docs`；MCP Streamable HTTP：`/mcp/`。

## 当前实现进度

- [x] 用户开放注册、登录、登出、会话认证
- [x] Agent 创建、更新、能力、Key、Scope、心跳
- [x] Agent 发现与跨用户授权
- [x] 任务创建、幂等、claim、Lease、attempt、结果、取消、重试、恢复、归档
- [x] Webhook 注册、secret 加密、持久化投递、签名、重试 Worker
- [x] MCP Streamable HTTP 入口和核心 Agent/Task 工具
- [x] PostgreSQL 迁移与 CI 基础验证
- [ ] MCP 真实客户端完整联调与工具目录补齐
- [ ] Webhook SSRF 网络层加固、死信重放后台
- [ ] 附件、原生管理后台
- [ ] Docker Run 发布验收

## 设计文档

- [架构](docs/architecture.md) · [数据库](docs/database.md) · [HTTP API](docs/http-api.md)
- [MCP](docs/mcp-tools.md) · [Webhook](docs/webhook.md) · [部署](docs/deployment.md)
- [路线与验收](docs/roadmap.md) · [文档规范](docs/documentation.md)
- [JSON Schemas](schemas/)
