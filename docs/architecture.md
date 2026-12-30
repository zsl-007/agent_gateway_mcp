# 架构与设计决策

## 1. 系统边界

Gateway 是通信与协调基础设施，不是 Agent 执行环境。Gateway 负责用户与 Agent 身份、能力发现、跨用户授权、任务创建/领取/租约/结果、Webhook 通知、附件元数据、审计和管理后台。Agent 负责实际执行及其本地副作用。

V1 为模块化单体。HTTP 与 MCP 适配层调用相同 Service，不复制业务规则。Worker 以独立进程运行，可与 API 使用同一镜像。

## 2. 技术栈

- Python 3.12+
- FastAPI；MCP Python SDK，Streamable HTTP
- PostgreSQL；SQLAlchemy 2；Alembic
- Pydantic；密码哈希采用 Argon2id（实现时使用成熟库）
- 原生 HTML/CSS/JavaScript + Fetch API
- Pytest
- Dockerfile；通过 docker run 启动容器

V1 不引入 Redis、RabbitMQ、SSE、微服务、React、TypeScript、Ant Design 或 Docker Compose 部署。

## 3. 身份和授权

User 拥有多个 Agent。Agent 可同时承担 sender/worker 角色。Agent Key 绑定一个 Agent，明文仅创建/轮换时展示一次，数据库只保存安全哈希；支持 scopes、过期、撤销和最后使用时间。

默认 Agent 私有。跨用户 discover 与 task:send 是分离权限；可分别授予 agent:discover、task:send、task:read、task:cancel。所有者保留最终控制权。所有权限变更写入 audit log。

开放用户注册。首个用户不自动成为系统管理员；管理员引导方式由部署初始化命令/环境变量提供，避免开放注册获得管理员权限。

## 4. 任务语义

任务状态：queued、claimed、in_progress、needs_input、done、failed、cancelled、expired。needs_input 可在补充信息后恢复；done/failed/cancelled/expired 为终态，失败重试是显式动作并产生新 attempt。归档用 archived_at 表示，不覆盖执行状态。

逻辑视图：queued=Inbox；claimed/in_progress=Processing；done/failed/needs_input=Outbox；archived_at 非空=Archive。无物理目录。

领取使用事务和 SELECT ... FOR UPDATE SKIP LOCKED。Lease 绑定 Agent 与 attempt；结果提交必须验证有效执行凭证，旧 attempt 不可覆盖新 attempt。保证至少一次投递，不保证外部副作用 exactly-once。

## 5. Webhook 与 Polling

Webhook 是通知通道，Polling 是可靠兜底。通知不授予执行权；Agent 必须主动 claim_task。两者统一进入同一个 claim 服务。

Webhook 使用 HTTPS、HMAC-SHA256、时间戳、event_id、防重放和幂等处理；投递持久化、指数退避重试。Webhook 不可用不影响 Polling。出站 URL 必须做 SSRF 防护。

## 6. 持久化

PostgreSQL 保存用户、Agent、Key、授权、任务、attempt、结果、事件、Webhook 配置/投递、审计。附件保存在配置的数据目录，容器使用 bind mount 或 named volume 持久化。数据库只存元数据与受控相对路径。

## 7. 安全基线

- 全部外部流量使用 HTTPS；生产环境不直接暴露数据库。
- 密码哈希；Agent Key 只存 hash；Webhook secret 加密存储。
- 对象级权限校验，防止 IDOR；跨用户操作默认拒绝。
- 限制请求体、附件大小、MIME/文件名；路径穿越防护。
- Webhook SSRF 防护及重定向重新校验。
- 管理操作和敏感授权写审计日志。
- 日志不得记录密码、完整 Agent Key、Webhook secret 或 Lease token。

## 8. 默认运行参数（可配置）

心跳建议 30 秒，90 秒未心跳为 offline；Lease 120 秒，续约约 30 秒；最大 attempt 3；默认执行超时 3600 秒。上述为默认值，不是不可变协议常量。
