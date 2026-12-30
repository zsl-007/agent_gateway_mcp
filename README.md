# Agent Gateway MCP

多用户、多 Agent 的任务协作网关。Gateway 负责身份、发现、授权、任务生命周期、通知和结果持久化；Agent 自主执行任务。

## V1 冻结基线

- Python 3.12+、FastAPI、MCP Python SDK、PostgreSQL、SQLAlchemy、Pydantic、Alembic。
- HTTP API 与 MCP 共用业务服务。
- 任务通知采用 Webhook + Polling；**不实现 SSE**。
- 用户开放注册；Agent 日常使用 Agent Key。
- 跨用户发现与派发必须显式授权。
- 任务状态存 PostgreSQL；附件存本地持久化目录。
- 管理后台使用原生 HTML、CSS、JavaScript，三者分离。
- Dockerfile 构建镜像，使用 `docker run` 部署；**不以 Docker Compose 作为部署方案**。

## 文档入口

- [架构与设计决策](docs/architecture.md)
- [数据库设计](docs/database.md)
- [HTTP API 契约](docs/http-api.md)
- [MCP 工具契约](docs/mcp-tools.md)
- [Webhook 与 Polling 协议](docs/webhook.md)
- [部署与运维](docs/deployment.md)
- [开发路线与验收](docs/roadmap.md)
- [文档维护规范](docs/documentation.md)

## 当前状态

规格文档已建立。实现按 M1 起步，所有协议变更必须先更新契约文档和 Schema，再实现代码。
