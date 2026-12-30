# HTTP API 契约（V1）

Base path: `/api/v1`。JSON UTF-8。时间采用 ISO-8601。用户会话用于管理后台；Agent API 使用 `Authorization: Bearer agk_...`。Agent Key 必须验证 scope 和对象归属。

## 通用错误

当前实现主要使用 FastAPI 标准错误响应；统一 ErrorResponse 格式将在 API hardening 阶段落地。HTTP 状态包括 400、401、403、404、409、413、422、429、500。

## Auth

| Method | Path | 说明 |
|---|---|---|
| POST | /auth/register | 开放注册，创建普通用户并登录 |
| POST | /auth/login | 用户登录 |
| POST | /auth/logout | 撤销当前会话 |
| GET | /auth/me | 当前用户信息 |

注册字段：username（3-64 字符）、password（至少 12 字符）、display_name（可选）。用户不能自行指定 admin 角色。

## Agent

| Method | Path | 说明 |
|---|---|---|
| POST | /agents | 创建 Agent |
| GET | /agents | 列出当前用户 Agent |
| GET | /agents/{agent_id} | Agent 详情（仅 Owner） |
| PATCH | /agents/{agent_id} | 更新 display_name、description、roles、metadata |
| POST | /agents/{agent_id}/heartbeat | Agent Key 心跳 |
| POST | /agents/discover | 按名称/能力发现当前可见 Agent |
| POST | /agents/{agent_id}/keys | 生成 Agent Key |
| GET | /agents/{agent_id}/keys | 列出 Key 元数据 |
| DELETE | /agents/{agent_id}/keys/{key_id} | 撤销 Key |

Agent 创建字段：agent_name、display_name、description、roles、capabilities、metadata、visibility（private/public，默认 private）。公开可发现不代表允许派发任务。角色只能是 client/worker。Key 明文只在创建响应返回一次，数据库只保存 SHA-256 哈希。当前默认 scope：agent:read、agent:heartbeat、task:send、task:receive、task:read、task:cancel。

Agent discovery 与跨用户授权接口尚未实现，属于 M2。

## Tasks

| Method | Path | 说明 |
|---|---|---|
| POST | /tasks | 发送任务（要求 task:send） |
| GET | /tasks | 列出当前 Agent 参与的任务（要求 task:read） |
| GET | /tasks/inbox | 列出当前 Agent queued 任务（要求 task:receive） |
| GET | /tasks/outbox | 列出当前 Agent 发出的终态结果 |
| POST | /tasks/claim | 原子领取下一个任务（要求 task:receive） |
| GET | /tasks/{task_id} | 任务详情 |
| POST | /tasks/{task_id}/start | 开始执行 |
| POST | /tasks/{task_id}/renew | 续约 Lease |
| POST | /tasks/{task_id}/progress | 写入进度事件 |
| POST | /tasks/{task_id}/result | 提交 done/failed/needs_input |
| GET | /tasks/{task_id}/result | 获取最新结果 |
| POST | /tasks/{task_id}/cancel | 发送方取消（要求 task:cancel） |
| POST | /tasks/{task_id}/retry | 发送方显式重试 |
| POST | /tasks/{task_id}/resume | needs_input 后提交补充信息并恢复 |
| POST | /tasks/{task_id}/archive | 归档终态任务 |

创建任务请求：

```json
{
  "task_id": "optional-client-task-id",
  "to_agent_id": "agt_target",
  "clientid": "client-001",
  "instruction": "任务说明",
  "priority": 5,
  "timeout": 3600,
  "deadline": null,
  "idempotency_key": "client-operation-001",
  "metadata": {}
}
```

发送方身份从 Agent Key 推导，不接受请求体伪造 from。跨用户派发在 M2 授权功能完成前一律拒绝。

领取成功返回 task、attempt_id、attempt_number、lease_token、lease_until。Lease token 只在 claim 响应明文返回，数据库只存哈希。默认 Lease 120 秒，续约上限不超过任务 timeout。

开始/续约请求：`{"lease_token":"agl_..."}`。进度请求增加 `progress` 对象和可选 `message`。needs_input 恢复请求：`{"input_response":{"destination":"Lisbon"}}`。

结果请求：

```json
{
  "lease_token": "agl_...",
  "attempt_id": "claim 响应返回的 UUID",
  "status": "done",
  "result": {"text": "完成"},
  "error": null,
  "input_request": null,
  "artifacts": []
}
```

status 支持 done、failed、needs_input。failed/needs_input 后可由发送方显式 retry（仍受 max_attempts 限制）。结果按 attempt 记录，历史不会被覆盖。

## Task Attachments

| Method | Path | 说明 |
|---|---|---|
| POST | /tasks/{task_id}/attachments | Agent 上传任务附件（multipart/form-data，最大 25 MiB） |
| GET | /tasks/{task_id}/attachments | 列出当前 Agent 可访问的附件元数据 |
| GET | /tasks/{task_id}/attachments/{artifact_id} | 下载附件，强制 application/octet-stream |

上传、列表和下载都要求 task:artifact scope，且只有任务发送方/接收方 Agent 可上传；任务可见性权限允许读取时可以列出/下载。存储使用 STORAGE_PATH 下由 Gateway 生成的 UUID 路径，不使用用户文件名作为路径。数据库只保存文件元数据、SHA-256 和 storage_key。Docker 部署必须将 STORAGE_PATH 挂载到持久化卷。

## Webhook（已实现基础版本）

| Method | Path | 说明 |
|---|---|---|
| POST | /agents/{agent_id}/webhooks | 用户会话创建 HTTPS Webhook，secret 只返回一次 |
| GET | /agents/{agent_id}/webhooks | 列出端点元数据，不返回 secret |
| DELETE | /agents/{agent_id}/webhooks/{webhook_id} | 禁用端点 |
| GET | /agents/{agent_id}/webhooks/{webhook_id}/deliveries | 查询最近投递记录 |

当前支持 task.available、task.cancelled、task.input_requested、task.result_submitted。Webhook Worker 使用持久化 delivery 队列、HMAC-SHA256 签名、指数退避和数据库行锁。投递 Worker 命令：`python -m app.workers.main`。生产环境必须配置 egress 网络策略；应用层 URL/DNS 检查不能替代网络隔离。

## Planned：权限、附件、MCP

跨用户权限 API、附件 API、MCP 工具清单尚未在服务端实现。对应契约见 architecture.md、mcp-tools.md；实现时须同步更新本文件和 OpenAPI。


## Management API（用户会话）

| Method | Path | 说明 |
|---|---|---|
| GET | /admin/overview | 当前用户工作区统计；管理员查看全局统计 |
| GET | /admin/tasks | 当前用户 Agent 相关任务；管理员查看全局任务 |
| POST | /admin/tasks/{task_id}/cancel | 发送方所有者/系统管理员取消任务 |
| POST | /admin/tasks/{task_id}/retry | 发送方所有者/系统管理员重试失败任务 |
| POST | /admin/tasks/{task_id}/archive | 任务相关用户/系统管理员归档终态任务 |
| GET | /admin/events | 当前用户可见任务事件；管理员查看全局事件 |
| GET | /admin/audit | 当前用户审计记录；管理员查看全局审计记录 |
| GET | /admin/users | 仅系统管理员：用户列表 |
| PATCH | /admin/users/{user_id}/status | 仅系统管理员：启用/禁用用户 |

管理后台由原生 HTML/CSS/JavaScript 实现，页面入口为 `/`，登录/注册入口为 `/login`，静态资源位于 `/static/`。首版包含总览、Agent/Key、任务、授权、Webhook、事件日志和管理员用户页面。系统管理员必须通过受控的 `python -m app.scripts.bootstrap_admin` 命令创建；公开注册不能创建管理员。
