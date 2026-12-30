# Changelog

## Unreleased

- V1 规格文档、JSON Schema、协议同步与 Docker Run 部署设计。
- M1：开放用户注册/登录/登出、用户会话认证。
- M1：Agent 创建/列表/详情/更新、能力注册、Agent Key 生成/撤销、Key 哈希存储、Scope 校验、心跳。
- M1：PostgreSQL 16 CI、Alembic 迁移验证、Python compile 和 pytest 全部通过。
- M3：新增 Task、TaskAttempt、TaskResult、TaskEvent 持久化模型及 Alembic 迁移。
- M3：新增任务创建、幂等、同用户派发、Inbox/Outbox、原子 claim、Lease、start、renew、progress、result、cancel、retry、resume、archive HTTP 服务。
- M3：新增 PostgreSQL 并发 claim 集成测试，以及任务重试、旧 attempt 防覆盖、取消、needs_input 恢复测试。
