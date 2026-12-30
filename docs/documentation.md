# 文档维护规范

文档是交付物，不是开发完成后的补充。

## 权威源

本仓库是 API、MCP、数据库、事件和协议版本的权威源。Skill 仓库只能同步 Schema 和面向 Agent 的说明，不得独立定义协议语义。

## 变更规则

- 新增/修改 HTTP API：同步更新 http-api.md、OpenAPI 和测试。
- 新增/修改 MCP 工具：同步更新 mcp-tools.md、工具 Schema 和示例。
- 数据库变化：新增 Alembic migration，更新 database.md/ER 图。
- Webhook 事件或签名变化：更新 webhook.md、事件 JSON Schema 和兼容性测试。
- 配置变化：更新 .env.example 与 deployment.md。
- 每个用户可见功能：更新 README 或相应操作文档。
- 每次发布更新 CHANGELOG（如未建立则创建）。

## PR 检查

- 文档与实现一致。
- 示例可复制，且不包含真实密钥。
- 版本兼容策略已说明。
- 测试覆盖新增行为和失败路径。
- 若影响 Skill 客户端，已准备同步变更。

## 版本策略

protocol_version 表示 API/MCP 协议兼容版本；schema_version 表示业务 JSON Schema 版本。新增可选字段通常兼容；删除字段、改变字段含义或改变必需行为需要主版本升级。
