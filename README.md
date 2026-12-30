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

健康检查：`/health`；就绪检查：`/ready`；API 文档：`/docs`。

## 当前实现进度

- [x] 工程结构、配置、SQLAlchemy 和 Alembic 基础
- [x] 用户开放注册、登录、登出、当前用户查询
- [x] Agent 创建、更新、列表、详情、能力注册
- [x] Agent Key 生成、撤销、Scope 校验与哈希存储
- [x] Agent 心跳
- [x] 任务创建、幂等、同用户派发、Inbox/Outbox
- [x] Claim、Lease、attempt、start、renew、progress、result
- [x] 取消、重试、needs_input 恢复、归档
- [x] Webhook 注册、secret 加密、事件持久化投递、HMAC 签名、重试 Worker
- [x] PostgreSQL 迁移与 CI 基础验证
- [ ] Agent 发现与跨用户授权
- [ ] Webhook SSRF 深度加固、重放后台、端到端联调
- [ ] MCP Streamable HTTP
- [ ] 附件、原生管理后台
- [ ] Docker Run 发布验收

## 设计文档

- [架构](docs/architecture.md) · [数据库](docs/database.md) · [HTTP API](docs/http-api.md)
- [MCP](docs/mcp-tools.md) · [Webhook](docs/webhook.md) · [部署](docs/deployment.md)
- [路线与验收](docs/roadmap.md) · [文档规范](docs/documentation.md)
- [JSON Schemas](schemas/)
