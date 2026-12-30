# Webhook 与 Polling 协议（V1）

**本项目不使用 SSE。** 通知使用 Webhook；Polling 是必须实现的兜底接收机制。通知只提示有任务可领取，Agent 必须主动调用 claim_task。

## 事件

V1 事件：
- `task.available`：有新任务可领取。
- `task.cancelled`：任务被取消。
- `task.input_requested`：发送方需要补充信息。
- `task.result_submitted`：任务结果已提交（按订阅和权限推送）。

事件 envelope：
```json
{
  "event_id":"uuid",
  "event_type":"task.available",
  "created_at":"2026-12-30T08:00:00Z",
  "protocol_version":"1.0",
  "data":{"task_id":"task_x","target_agent_id":"agt_x"}
}
```
Webhook payload 不包含完整任务指令或凭证；接收方通过认证 API 拉取和领取。

## 注册

Agent 注册 HTTPS URL、订阅事件和 secret。生产默认拒绝 loopback、link-local、私网、云元数据地址；每次 DNS 解析和重定向都重新校验，阻止 DNS rebinding。部署管理员可配置受控内网 allowlist。仅支持 HTTP(S)，生产强制 HTTPS。

## 签名

请求头：
- `X-Agent-Gateway-Event-Id`
- `X-Agent-Gateway-Timestamp`（Unix 秒）
- `X-Agent-Gateway-Signature`（`v1=<hex>`）

签名串：`{timestamp}.{raw_request_body}`；签名为 HMAC-SHA256(secret, signing_string)。接收方用恒定时间比较；允许时间偏差默认 300 秒。event_id 必须持久化去重。Webhook secret 只在创建/轮换时展示，服务端加密存储。

## 投递与重试

每个 webhook/event 生成唯一 delivery。收到 2xx 视为传输成功，不代表任务领取成功。连接/响应超时、429、5xx 可重试；其他 4xx 默认不重试并标记配置错误（可配置例外）。指数退避并加入 jitter，建议最多 8 次，最终失败进入 dead-letter 状态并可在后台重放。重放保留原 event_id，并记录人工操作审计。

Worker 通过数据库锁安全领取到期 delivery；多个 Worker 可并发运行。投递至少一次，接收端必须幂等。

## Polling

Agent 定期调用 `GET /tasks/inbox` 或 MCP `list_inbox`，再调用 claim_task。建议默认 30 秒并加入 jitter/backoff；可提供有限等待的长轮询，但不使用 SSE。Webhook 失效或无公网入口的 Agent 依赖 Polling。

## 安全

不得记录 secret、签名原文或任务凭证。限制 payload 大小、请求频率和目标 URL。签名验证必须使用原始 body 字节。轮换 secret 支持短暂双密钥窗口（若实现）；撤销后立即拒绝旧签名。
