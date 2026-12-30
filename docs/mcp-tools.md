# MCP 工具契约（V1）

MCP 使用 Streamable HTTP，建议挂载路径 `/mcp`。MCP 与 HTTP 使用同一 Service、同一鉴权和授权规则。Agent 使用 Agent Key；禁止通过工具参数传入或覆盖调用者身份。

## 工具目录

### 身份与 Agent
- `register_agent`：在已认证用户上下文创建 Agent（若 Agent 创建仅允许用户会话，则工具应引导使用管理 API）。
- `update_agent`：更新自身 Agent 元数据。
- `heartbeat`：更新在线状态。
- `get_agent_info`：获取自身信息。
- `generate_agent_key`、`revoke_agent_key`：仅具备管理 scope 的调用者可用；明文只返回一次。

### 发现与授权
- `discover_agents`：按名称、能力、可见性发现 Agent。
- `get_agent_detail`：查看有权访问的详情。
- `list_agent_capabilities`：查询能力。
- `request_agent_access`：请求所有者授权。
- `list_agent_permissions`：列出当前主体有权查看的授权。

### 任务发送
- `send_task`：创建任务。
- `get_task`：查询任务。
- `list_my_tasks`：列出当前 Agent 的任务。
- `get_task_result`：读取有权访问的结果。
- `cancel_task`：取消任务。

### 任务接收与执行
- `list_inbox`、`claim_task`、`start_task`
- `update_task_progress`、`renew_task_lease`
- `submit_task_result`、`request_task_input`、`resume_task`

### 结果管理
- `list_outbox`、`acknowledge_result`、`archive_task`、`list_archive`

### Webhook
- `register_webhook`、`update_webhook`、`disable_webhook`、`get_webhook_status`

## 工具 Schema 约束

所有工具采用严格输入 Schema，拒绝额外身份字段。字符串设长度上限；分页有上限；priority、timeout、deadline 有范围校验。任务发送的 from_agent_id 由认证上下文确定。claim_task 返回执行凭证；结果工具必须携带 attempt_id 和 lease_token。

## 错误处理

工具错误使用稳定的业务 code：authentication_required、permission_denied、agent_disabled、agent_offline、task_not_found、task_conflict、lease_expired、lease_mismatch、idempotency_conflict、validation_error、rate_limited。错误不得泄露其他租户资源是否存在。

## 版本

MCP 工具的新增可选字段向后兼容；删除工具、重命名字段或改变语义需要协议主版本升级。每个工具文档必须有示例输入、输出、权限 scope 和错误码。
