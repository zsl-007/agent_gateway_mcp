# V1 开发路线与验收

## 当前进度（2026-12-30）

- [x] M0 工程基础、架构/协议/数据库文档、CI 质量门禁。
- [x] M1 用户开放注册/登录、Agent 创建与更新、Agent Key、Scope 校验、心跳。
- [x] M2 Agent private/public 可见性、按名称/能力发现、用户/Agent 级授权、task:send/read/cancel 权限校验与撤销。
- [~] M3 任务状态机、原子领取、Lease、attempt、结果、重试、归档（基础 HTTP/API 与数据库已实现，持续补齐边界条件）。
- [~] M4 Webhook 注册、加密 Secret、HMAC 签名、持久化投递、重试 Worker 已实现；SSRF 网络层防护、投递死信管理和端到端联调待完成。
- [~] M5 MCP Streamable HTTP 已挂载并实现核心任务工具；真实客户端联调和完整工具目录待完成。
- [~] M6 原生 HTML/CSS/JS 管理后台、用户/Agent/任务/授权/Webhook/事件页面和本地附件 API 已建立；系统设置、附件管理 UI 和更多管理操作待完成。
- [ ] M7 Dockerfile、docker run、迁移、备份恢复。
- [ ] M8 Hermes/Codex/WorkBuddy 联调和发布。

## 里程碑验收标准

### M1
- 开放注册只创建普通用户；用户登录/登出成功。
- 一个用户可创建多个 Agent；Agent Key 创建时只显示一次，撤销后失效。
- Agent Key scope 生效，用户只能管理自己拥有的 Agent。
- 心跳更新在线状态；默认 90 秒无心跳由 Worker 标记 offline；disabled Agent 不可使用 Key。

### M2
- 默认私有 Agent 不可被其他用户发现；显式授权后可发现。
- discover 授权不自动包含 send；撤销后新任务派发立即拒绝。

### M3
- 并发 claim 最多一个成功；Lease 到期可重新领取。
- 旧 attempt 不能提交覆盖新结果；任务超时和取消使 Lease 失效。
- done、failed、needs_input 的结果校验正确。
- 创建幂等请求不产生重复任务；不同 body 复用幂等键返回冲突。
- 结果、attempt、事件永久保留，除非管理员显式清理。

### M4
- Webhook 使用 HMAC 签名、时间戳和 event_id；重放不能触发重复执行。
- 失败重试可观测；Polling 作为 Webhook 兜底。
- SSRF 防护阻止 loopback、link-local、私网和云元数据访问。

### M5
- MCP 与 HTTP 共用业务服务；MCP 工具 schema 与 HTTP 契约一致。
- MCP HTTP 入口必须验证 Agent Key，工具按 scope 和对象权限授权。
- MCP Inspector/真实客户端完成 initialize、tools/list、tools/call 联调。

### M6-M8
- 附件权限隔离、路径穿越防护、容器重启数据不丢。
- 管理后台按用户隔离资源；管理员清理有二次确认和审计。
- Docker Run 可部署 Gateway/Worker/PostgreSQL；升级和恢复文档可执行。
- Hermes/Codex/WorkBuddy 真实版本联调通过。

## 当前已实现 API

- Auth：注册、登录、登出、当前用户
- Agent：创建/列表/详情/更新、心跳、Key 管理、discover
- Permission：创建/列表/撤销授权
- Task：创建、列表、inbox/outbox、claim、start、renew、progress、result、cancel、retry、resume、archive
- Webhook：注册、列表、禁用、delivery 状态查询
- Admin：overview、任务/事件列表、管理员用户列表与启停
- MCP：/mcp/，核心任务、发现和心跳工具

## 开发质量门禁

每个阶段必须更新 CHANGELOG、API/Schema 文档和本文件；CI 必须通过 Python compile、PostgreSQL Alembic upgrade 和 pytest。尚未实现的接口必须标记 planned，不得写成已交付。
