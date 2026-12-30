# HTTP API 契约（V1）

Base path: `/api/v1`。JSON UTF-8。时间采用 ISO-8601 UTC/offset 时间。认证：用户会话用于管理后台；Agent API 使用 `Authorization: Bearer agk_...`。敏感接口必须校验 scope 和对象归属。

## 通用响应

成功响应返回资源 JSON；列表使用 `items`、`next_cursor`。错误统一为：
```json
{"error":{"code":"permission_denied","message":"Permission denied","details":{},"request_id":"..."}}
```
常见 HTTP 状态：400 参数错误、401 未认证、403 无权限、404 不存在或不可见、409 状态冲突/幂等冲突、413 文件过大、422 Schema 错误、429 限流、500 服务错误。

## 认证与用户

| Method | Path | 说明 |
|---|---|---|
| POST | /auth/register | 开放注册，创建普通用户 |
| POST | /auth/login | 用户登录 |
| POST | /auth/logout | 撤销当前会话 |
| GET | /auth/me | 当前用户信息 |

注册请求：`{username,password,display_name?}`。注册永远不能自行指定 admin 角色。

## Agent

| Method | Path | 说明 |
|---|---|---|
| POST | /agents | 创建 Agent |
| GET | /agents | 列出当前用户 Agent |
| GET | /agents/{agent_id} | Agent 详情（按权限） |
| PATCH | /agents/{agent_id} | 更新描述、能力、角色等 |
| POST | /agents/{agent_id}/heartbeat | 心跳 |
| POST | /agents/discover | 按能力/名称发现可见 Agent |
| POST | /agents/{agent_id}/keys | 生成 Agent Key |
| GET | /agents/{agent_id}/keys | 列出 Key 元数据 |
| DELETE | /agents/{agent_id}/keys/{key_id} | 撤销 Key |

Agent 创建字段：agent_name、display_name、description、roles、capabilities、metadata。Key 明文只在创建/轮换响应返回一次。

## 跨用户授权

| Method | Path | 说明 |
|---|---|---|
| GET | /permissions | 查看我授予/获得的权限 |
| POST | /permissions | 创建授权 |
| GET | /permissions/{id} | 授权详情 |
| DELETE | /permissions/{id} | 撤销授权 |

授权粒度至少支持 agent:discover、task:send、task:read、task:cancel；discover 不自动包含 send。

## 任务

| Method | Path | 说明 |
|---|---|---|
| POST | /tasks | 创建/派发任务 |
| GET | /tasks | 按权限列出任务 |
| GET | /tasks/{task_id} | 任务详情 |
| GET | /tasks/inbox | 当前 Agent 待领取任务 |
| GET | /tasks/outbox | 当前 Agent 发出的任务/结果 |
| POST | /tasks/{task_id}/claim | 原子领取 |
| POST | /tasks/{task_id}/start | 开始执行 |
| POST | /tasks/{task_id}/progress | 更新进度 |
| POST | /tasks/{task_id}/renew | 续约 Lease |
| POST | /tasks/{task_id}/result | 提交结果 |
| POST | /tasks/{task_id}/cancel | 取消 |
| POST | /tasks/{task_id}/retry | 显式重试 |
| POST | /tasks/{task_id}/archive | 归档 |

任务创建请求：
```json
{
  "clientid":"client-001",
  "taskid":"optional-client-task-id",
  "from":{"agent_id":"agt-sender"},
  "to":{"agent_id":"agt-worker"},
  "instruction":"任务说明",
  "priority":5,
  "timeout":3600,
  "deadline":null,
  "idempotency_key":"client-operation-001",
  "metadata":{},
  "attachments":[]
}
```
服务端生成权威 task_id；如果客户端提供 taskid，仅在满足命名空间和唯一性规则时接受。实际 sender 以认证 Agent 为准，不能信任请求体伪造 from。

Claim 请求可包含 wait_seconds（上限由服务端限制）。成功返回 task、attempt_id、lease_token、lease_until。Lease token 仅在执行流程中返回，服务端只存哈希。

结果请求：
```json
{"attempt_id":"uuid","lease_token":"secret","status":"done","result":{"text":"完成"},"error":null,"artifacts":[]}
```
status 支持 done、failed、needs_input。failed 必须提供 error.code/message；needs_input 必须提供 input_request.question。提交结果需幂等。

## Webhook

| Method | Path | 说明 |
|---|---|---|
| POST | /agents/{agent_id}/webhooks | 注册端点 |
| GET | /agents/{agent_id}/webhooks | 列出端点元数据 |
| PATCH | /webhooks/{webhook_id} | 修改端点/订阅 |
| DELETE | /webhooks/{webhook_id} | 禁用端点 |
| GET | /webhooks/{webhook_id}/deliveries | 查看投递记录 |

## 附件

| Method | Path | 说明 |
|---|---|---|
| POST | /tasks/{task_id}/artifacts | 上传附件 |
| GET | /artifacts/{artifact_id} | 下载（权限校验） |
| DELETE | /artifacts/{artifact_id} | 删除（策略与审计校验） |

## 系统与后台

GET /health、GET /ready；GET /metrics 仅内部/管理员访问。管理后台所有用户资源查询按 owner/授权范围过滤。系统管理员接口另行校验 admin 角色。

## 幂等与分页

任务创建支持 Idempotency-Key 或 body.idempotency_key；相同主体、相同 Key、相同请求返回原任务；不同请求冲突返回 409。列表使用 cursor pagination，限制最大 page size。API 的完整 Pydantic 字段约束必须与本契约和 OpenAPI 保持同步。
