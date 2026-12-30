# 数据库设计（V1）

PostgreSQL 是任务和身份数据的权威存储。时间统一使用 timestamptz，主键优先 UUID，业务 ID 单独唯一约束。JSONB 仅用于扩展 metadata，不替代关系字段。

## ER 关系概览

```mermaid
erDiagram
  users ||--o{ agents : owns
  users ||--o{ user_sessions : has
  agents ||--o{ agent_keys : authenticates
  agents ||--o{ agent_capabilities : advertises
  agents ||--o{ agent_webhooks : configures
  users ||--o{ agent_permissions : grants
  agents ||--o{ tasks : sends
  agents ||--o{ tasks : receives
  tasks ||--o{ task_attempts : attempts
  tasks ||--o{ task_results : produces
  tasks ||--o{ task_events : records
  tasks ||--o{ task_artifacts : attaches
  agent_webhooks ||--o{ webhook_deliveries : delivers
  users ||--o{ audit_logs : acts
```

## 表定义

### users
- id UUID PK
- username CITEXT UNIQUE NOT NULL
- password_hash TEXT NOT NULL
- display_name TEXT
- status TEXT CHECK active/disabled
- system_role TEXT CHECK user/admin
- created_at, updated_at TIMESTAMPTZ

### user_sessions
- id UUID PK；user_id FK users
- token_hash TEXT UNIQUE；expires_at、revoked_at、created_at
- 只保存会话 token 哈希。

### agents
- id UUID PK；agent_id TEXT UNIQUE（公开稳定标识）
- owner_user_id FK users
- agent_name TEXT；display_name TEXT；description TEXT
- status TEXT（offline/online/disabled）
- visibility TEXT（private/public，默认 private）
- roles JSONB；metadata JSONB
- last_heartbeat_at、created_at、updated_at

约束：UNIQUE(owner_user_id, agent_name)。

### agent_keys
- id UUID PK；agent_id FK agents
- key_prefix TEXT；key_hash TEXT UNIQUE
- scopes JSONB；expires_at、revoked_at、last_used_at、created_at
- 不保存明文 Key。

### agent_capabilities
- id UUID PK；agent_id FK agents
- capability TEXT；description TEXT；metadata JSONB
- UNIQUE(agent_id, capability)

### agent_permissions
- id UUID PK；owner_user_id FK users
- target_agent_id FK agents；grantee_user_id FK users；grantee_agent_id FK agents NULL
- permissions JSONB；expires_at；status；created_at；revoked_at
- 目标 Agent 所有者必须与 owner_user_id 一致；权限服务校验该不变量。

### tasks
- id UUID PK；task_id TEXT UNIQUE
- tenant_id FK users（发起用户）
- client_id TEXT NULL
- from_agent_id FK agents；to_agent_id FK agents
- instruction TEXT；status TEXT；priority SMALLINT
- timeout_seconds INTEGER；deadline TIMESTAMPTZ
- attempt_count INTEGER；max_attempts INTEGER
- lease_until TIMESTAMPTZ NULL
- idempotency_key TEXT NULL；correlation_id UUID NULL；parent_task_id UUID NULL
- metadata JSONB；created_at、updated_at、started_at、finished_at、archived_at
- 对发起方建立幂等唯一约束（tenant_id, from_agent_id, idempotency_key）并允许 NULL。
- 索引：(to_agent_id,status,priority,created_at)、(from_agent_id,created_at)、(tenant_id,status)、queued 部分索引。

### task_attempts
- id UUID PK；task_id FK tasks；agent_id FK agents
- attempt_number INTEGER；lease_token_hash TEXT
- status TEXT；started_at、heartbeat_at、finished_at
- error_code、error_message
- UNIQUE(task_id, attempt_number)

### task_results
- id UUID PK；task_id FK tasks；attempt_id FK task_attempts
- status TEXT；result JSONB；error JSONB；submitted_at
- 一个 attempt 至多一个最终结果；保留历史 attempt 结果。

### task_events
- id UUID PK；task_id FK tasks；event_type TEXT；actor_agent_id FK agents NULL
- payload JSONB；created_at
- 索引(task_id,created_at)。

### task_artifacts
- id UUID PK；task_id FK tasks；uploaded_by_agent_id FK agents
- storage_key TEXT；original_filename TEXT；content_type TEXT；size_bytes BIGINT；sha256 TEXT；created_at
- storage_key 是服务端生成的相对标识，不接受用户路径。

### agent_webhooks
- id UUID PK；agent_id FK agents
- url TEXT；secret_ciphertext TEXT；enabled BOOLEAN
- subscribed_events JSONB；created_at、updated_at、last_success_at
- 每个 Agent 可有多端点；URL 校验由 Webhook 服务执行。

### webhook_deliveries
- id UUID PK；webhook_id FK agent_webhooks；event_id UUID
- event_type TEXT；payload JSONB；status TEXT
- attempt_count INTEGER；next_attempt_at TIMESTAMPTZ
- last_http_status INTEGER；last_error TEXT；created_at、delivered_at
- UNIQUE(webhook_id,event_id)。

### audit_logs
- id UUID PK；actor_user_id FK users NULL；actor_agent_id FK agents NULL
- action TEXT；resource_type TEXT；resource_id TEXT；details JSONB；created_at
- 禁止记录凭证原文。

### system_settings
- key TEXT PK；value JSONB；updated_at TIMESTAMPTZ

## 删除与保留

任务、结果、事件默认永久保留。管理员手动清理必须显式选择范围、二次确认并写审计；不得因用户删除 Agent 而级联删除历史任务。用户/Agent 禁用优先于物理删除。附件清理需先确认引用关系和保留策略。

## 迁移要求

所有结构变化使用 Alembic；迁移必须可审查、可回滚（数据迁移需说明不可逆部分），不得在应用启动时静默建表。
