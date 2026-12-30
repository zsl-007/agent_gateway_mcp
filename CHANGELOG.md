# Changelog

## Unreleased

- V1 规格文档、JSON Schema、协议同步与 Docker Run 部署设计。
- M1：开放用户注册/登录/登出、用户会话认证。
- M1：Agent 创建/列表/详情/更新、能力注册、Agent Key 生成/撤销、Key 哈希存储、Scope 校验、心跳。
- M1：PostgreSQL 16 CI、Alembic 迁移验证、Python compile 和 pytest 全部通过。
- M3：新增 Task、TaskAttempt、TaskResult、TaskEvent 持久化模型及 Alembic 迁移。
- M3：任务创建、幂等、同用户派发、Inbox/Outbox、原子 claim、Lease、start、renew、progress、result、cancel、retry、resume、archive。
- M3：PostgreSQL 并发 claim 集成测试，以及重试、旧 attempt 防覆盖、取消、needs_input 恢复测试。
- M4：Webhook 注册/禁用/投递记录 API，Secret Fernet 加密，HMAC-SHA256 签名，URL/公网 DNS 校验，禁用重定向。
- M4：持久化 webhook delivery 队列、指数退避重试、独立 Docker Worker 入口及签名/SSRF/secret 管理测试。
- CI 已通过 PostgreSQL 16 Alembic 全量迁移、Python compile 和 pytest。

- M2：Agent private/public visibility、Agent discover API、用户/Agent 级权限授予与撤销；按 agent:discover/task:send/task:read/task:cancel 独立校验。
- M2：跨用户派发授权、发现与发送权限分离、公开发现不自动授权派发；新增权限隔离集成测试。
