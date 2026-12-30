# Changelog

## Unreleased

- V1 规格文档、JSON Schema、协议同步与 Docker Run 部署设计。
- M1：开放用户注册/登录/登出、用户会话认证。
- M1：Agent 创建/列表/详情/更新、能力注册、Agent Key 生成/撤销、Key 哈希存储、Scope 校验、心跳。
- M1：PostgreSQL 16 CI、Alembic 迁移验证、Python compile 和 pytest 全部通过。
- M2：Agent private/public visibility、Agent discover API、用户/Agent 级权限授予与撤销；独立校验 agent:discover/task:send/task:read/task:cancel。
- M3：Task、TaskAttempt、TaskResult、TaskEvent 持久化和完整 HTTP 任务生命周期；PostgreSQL 并发 claim 测试。
- M4：Webhook 注册/禁用/投递记录 API，Secret Fernet 加密，HMAC-SHA256 签名，URL/DNS 公网校验、禁用重定向。
- M4：持久化 delivery 队列、指数退避重试、独立 Worker 入口及签名/SSRF/secret 测试。
- M5：挂载 FastMCP Streamable HTTP，MCP 请求验证 Agent Key，工具级 Scope 校验；实现心跳、发现、派发、Inbox、claim、Lease、进度、结果、取消、重试、恢复、归档等工具。
- CI 持续验证 PostgreSQL Alembic 全量迁移、Python compile 和 pytest。
