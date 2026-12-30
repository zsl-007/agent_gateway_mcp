# Changelog

## Unreleased

- V1 规格文档、JSON Schema、协议同步与 Docker Run 部署设计。
- M1：开放用户注册/登录/登出、用户会话认证。
- M1：Agent 创建/列表/详情/更新、能力注册、Agent Key 生成/撤销、Key 哈希存储、Scope 校验、心跳。
- M1：增加 PostgreSQL 16 CI 服务、Alembic 迁移验证、Python compile 和 pytest；Hatchling 包发现配置已修复。
- M2/M3：新增 Task、TaskAttempt、TaskResult、TaskEvent 持久化模型及 Alembic 迁移。
- M2/M3：新增任务创建、幂等、同用户派发、Inbox/Outbox、claim、Lease、start、renew、result、cancel、retry、archive HTTP 服务。
- M2/M3：增加任务全流程、幂等和跨用户拒绝测试；继续补齐并发、租约回收和边界测试。
