# Changelog

## Unreleased

- V1 规格文档、JSON Schema、协议同步与 Docker Run 部署设计。
- M1：开放用户注册/登录/登出、用户会话认证。
- M1：Agent 创建/列表/详情/更新、能力注册、Agent Key 生成/撤销、Key 哈希存储、Scope 校验、心跳。
- M2：Agent private/public visibility、Agent discover API、用户/Agent 级权限授予与撤销；独立校验 agent:discover/task:send/task:read/task:cancel。
- M3：Task、TaskAttempt、TaskResult、TaskEvent 持久化和完整 HTTP 任务生命周期；PostgreSQL 并发 claim、Lease 到期回收和 attempt exhaustion 测试。
- M4：Webhook 注册/禁用/投递记录 API，Secret Fernet 加密，HMAC-SHA256 签名，URL/DNS 公网校验、禁用重定向。
- M4：持久化 delivery 队列、指数退避重试、独立 Worker 入口及签名/SSRF/secret 测试。
- M5：挂载 FastMCP Streamable HTTP，MCP 请求验证 Agent Key，工具级 Scope 校验；实现核心发现和任务工具；关闭 MCP GET server-push/SSE。
- M6：原生 HTML/CSS/JavaScript 管理后台、登录/注册页面、用户/Agent/任务/权限/Webhook/事件页面及管理 API。
- 增加系统管理员 bootstrap 命令；开放注册不能创建管理员。
- CI 验证 PostgreSQL Alembic 全量迁移、Python compile、pytest 和 Docker 镜像构建。

- M6：原生管理后台首页/登录页、CSS/JS 分离、用户工作区概览、Agent/Key、任务、授权、Webhook、事件日志与管理员用户管理 API。
- M6：增加 TaskArtifact 元数据、25 MiB 本地持久化上传/下载 API、路径穿越防护、SHA-256 校验和与授权隔离。

- M6：新增 audit_logs 持久化审计表、用户/Agent/Key/权限/Webhook/管理员操作记录及按用户隔离的审计查询 API。

- M1：Worker 增加心跳超时扫描，默认 90 秒未心跳标记 Agent offline，并记录审计事件。

- M1：Agent 所有者可禁用/重新启用 Agent；禁用后 Agent Key HTTP/MCP 认证立即拒绝。

- 2026-12-31：服务端 CI 31 项测试全部通过；Python/JS/Shell 语法检查、PostgreSQL 迁移、Docker 镜像构建、Docker Run Gateway 重启后数据库与附件持久化验证、独立 Worker 启动检查全部通过。
- 2026-12-31：Skill 仓库 CI 通过；更新 V1 路线图，明确生产环境恢复演练、Webhook egress 策略和真实 Agent 平台联调仍为部署/集成阶段工作。
