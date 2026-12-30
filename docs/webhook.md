# Webhook 与 Polling 协议（V1）

**本项目不使用 SSE。** 通知使用 Webhook；Polling 是必须实现的兜底接收机制。通知只提示有任务可领取，Agent 必须主动调用 claim API。

## 事件

V1 事件：
- `task.available`：有新任务可领取。
- `task.cancelled`：任务被取消。
- `task.input_requested`：发送方需要补充信息。
- `task.result_submitted`：任务结果已提交。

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

## 当前已实现接口

- `POST /api/v1/agents/{agent_id}/webhooks`：注册 HTTPS URL 和事件订阅；创建响应只显示一次 secret。
- `GET /api/v1/agents/{agent_id}/webhooks`：查看端点元数据，不返回 secret。
- `DELETE /api/v1/agents/{agent_id}/webhooks/{webhook_id}`：禁用端点。
- `GET /api/v1/agents/{agent_id}/webhooks/{webhook_id}/deliveries`：查看投递记录。
- Task 创建、取消、重试、恢复和结果提交会创建对应的持久化投递记录。
- `python -m app.workers.main` 运行独立投递 Worker。

## URL 与 SSRF 防护

仅接受 HTTPS；拒绝 URL 凭证、fragment、localhost、本地后缀和非公网 IP。每次投递前重新解析 DNS，发现非公网地址即将 delivery 标记为 failed；HTTP 重定向关闭。生产部署必须再通过防火墙/容器出站策略禁止访问 loopback、私网、link-local、云元数据及管理网段。

DNS 解析校验和 HTTP 连接之间仍存在 DNS rebinding/TOCTOU 风险，因此生产环境必须实施 egress 网络隔离，不能仅依赖应用层校验。当前版本不支持内网 allowlist。

## 签名

请求头：
- `X-Agent-Gateway-Event-Id`
- `X-Agent-Gateway-Timestamp`（Unix 秒）
- `X-Agent-Gateway-Signature`（`v1=<hex>`）

签名串：`{timestamp}.{raw_request_body}`；签名为 HMAC-SHA256(secret, signing_string)。接收方使用恒定时间比较；允许时间偏差建议 300 秒。event_id 必须持久化去重。Webhook secret 使用 APP_SECRET_KEY 派生的 Fernet 密钥加密存储，仅在创建时返回。当前版本没有自动密钥轮换迁移；轮换 APP_SECRET_KEY 前必须先使用旧密钥解密并用新密钥重加密全部 webhook secret，且 Gateway/Worker 必须同时切换。直接更换会导致已有 Webhook 无法投递。

## 投递与重试

每个 webhook/event 生成唯一 delivery。收到 2xx 视为传输成功，不代表任务领取成功。连接/响应超时、429、5xx 可重试；其他 4xx 标记为 failed。使用指数退避和 jitter，最多 8 次。当前版本已记录 delivery 状态、尝试次数、最后 HTTP 状态和错误摘要；管理后台重放功能尚未实现。

Worker 使用数据库锁领取到期 delivery；多个 Worker 可并发运行。投递至少一次，接收端必须幂等。

## Polling

Agent 定期调用 `GET /api/v1/tasks/inbox`，再调用 `POST /api/v1/tasks/claim`。建议默认 30 秒并加入 jitter/backoff；Webhook 失效或无公网入口的 Agent 依赖 Polling。当前没有 SSE 实现。
