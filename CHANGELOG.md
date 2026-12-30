# Changelog

## Unreleased
- 建立 V1 架构、数据库、HTTP API、MCP、Webhook、部署和开发路线规格。
- 增加 Agent、Task、Result、Webhook Event、Error JSON Schema，作为客户端同步依据。
- 启动 M1：FastAPI/SQLAlchemy/Alembic 工程、开放注册、用户会话认证。
- 实现 Agent 创建/列表/详情、能力注册、Agent Key 生成/撤销/Scope 校验、心跳。
- 增加基础认证与 Agent 生命周期测试，以及 GitHub Actions CI 工作流。
