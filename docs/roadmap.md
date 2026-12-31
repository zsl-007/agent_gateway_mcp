# V1 开发路线与验收

## 当前进度（2026-12-31）

- [x] M0 工程基础、架构/协议/数据库文档、CI 质量门禁。
- [x] M1 用户开放注册/登录/登出、Agent 创建与更新、Agent Key、Scope 校验、心跳、禁用/启用。
- [x] M2 Agent private/public 可见性、按名称/能力发现、用户/Agent 级授权、task:send/read/cancel 权限校验与撤销。
- [x] M3 任务状态机、原子领取、Lease、attempt、结果、needs_input/resume、幂等、取消、重试、归档；PostgreSQL 并发领取测试通过。
- [~] M4 Webhook 注册、加密 Secret、HMAC 签名、持久化投递、指数退避重试和独立 Worker 已实现；应用层 URL/DNS 校验已实现，生产环境仍必须配置 egress 网络策略；死信管理 UI 和真实外部端点联调待完成。
- [x] M5 MCP Streamable HTTP、Agent Key 认证、Scope 校验、核心发现/任务工具；MCP 不使用 SSE/server-push。
- [x] M6 原生 HTML/CSS/JS 基础管理后台：总览、用户管理、Agent/Key、任务、跨用户授权、Webhook、任务事件与审计日志；管理操作包括用户/Agent 启停、Key/授权/Webhook 撤销、任务取消/重试/归档。
- [~] M7 Dockerfile 与 Docker Run 部署已实现；CI 已验证镜像构建、Gateway 重启后数据库和附件卷数据保留、独立 Worker 启动。备份脚本语法检查已通过，但生产环境备份/恢复演练尚未执行。
- [ ] M8 Hermes、Codex、WorkBuddy 等真实版本端到端联调和发布；需要在目标 Agent 的实际运行环境完成连接验证。

## V1 自动化验收结果

最近一次服务端 CI：**31 passed, 1 warning**。Python 编译、运维 Shell 脚本语法、管理后台 JavaScript 语法、PostgreSQL Alembic 全量迁移、pytest、Docker 镜像构建和 Docker Run 冒烟测试全部通过。

Docker Run 冒烟测试实际覆盖：
- Gateway 容器启动、健康/就绪端点和管理页面。
- 开放注册、创建两个 Agent、签发 Agent Key、创建任务。
- 上传附件后销毁并重建 Gateway 容器。
- 使用原 Agent Key 下载附件并逐字节比较，验证数据库与附件持久化卷跨容器重启保留。
- 使用已注册会话访问当前用户接口。
- 独立 Worker 容器启动并进入 Webhook delivery worker 主循环。

Skill 仓库最近一次 CI 已通过。

## 里程碑验收标准

### M1：身份与 Agent
- 开放注册只创建普通用户；用户登录/登出成功。
- 一个用户可创建多个 Agent；Agent Key 创建时只显示一次，撤销后失效。
- Agent Key scope 生效，用户只能管理自己拥有的 Agent。
- 心跳更新在线状态；默认 90 秒无心跳由 Worker 标记 offline；disabled Agent 不可使用 Key。

### M2：发现与授权
- 默认私有 Agent 不可被其他用户发现；显式授权后可发现。
- discover 授权不自动包含 send；撤销后新任务派发立即拒绝。
- task:read 与 task:cancel 分离，只有取消权限不能读取任务指令或结果。

### M3：任务生命周期
- 并发 claim 最多一个成功；Lease 到期可重新领取。
- 旧 attempt 不能提交覆盖新结果；任务超时和取消使 Lease 失效。
- done、failed、needs_input 的结果校验正确；needs_input 可携带上下文恢复。
- 创建幂等请求不产生重复任务；不同 body 复用幂等键返回冲突。
- 结果、attempt、事件永久保留，除非管理员显式清理。

### M4：通知与交付
- Webhook 使用 HMAC 签名、时间戳和 event_id；接收方按 event_id 去重。
- 失败重试可观测；Polling 作为 Webhook 兜底。
- 生产网络策略阻止 Worker 访问 loopback、link-local、私网和云元数据地址。

### M5：MCP
- MCP 与 HTTP 共用业务服务；MCP 工具按 scope 和对象权限授权。
- MCP Streamable HTTP 验证 Agent Key；不提供 SSE/server-push。

### M6-M8：管理、部署和真实客户端
- 管理后台按用户隔离资源；管理员操作有审计。
- 附件权限隔离、路径穿越防护、容器重启数据不丢。
- Docker Run 可部署 Gateway/Worker/PostgreSQL；升级和恢复文档可执行。
- Hermes/Codex/WorkBuddy 真实版本联调通过。

## 当前已实现 API

- Auth：注册、登录、登出、当前用户
- Agent：创建/列表/详情/更新、心跳、Key 管理、discover
- Permission：创建/列表/撤销授权
- Task：创建、列表、inbox/outbox、claim、start、renew、progress、result、cancel、retry、resume、archive、附件上传/列表/下载
- Webhook：注册、列表、禁用、delivery 状态查询
- Admin：overview、任务/事件/审计列表、管理员用户列表与启停、任务管理操作
- MCP：/mcp/，核心任务、发现和心跳工具

## 开发质量门禁

每个阶段必须更新 CHANGELOG、API/Schema 文档和本文件；CI 必须通过 Python compile、PostgreSQL Alembic upgrade、pytest、前端 JavaScript 语法检查和 Docker Run 冒烟测试。尚未实现的接口必须标记 planned，不得写成已交付。
