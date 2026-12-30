# MCP 工具契约（V1）

MCP 使用 Python MCP SDK FastMCP + Streamable HTTP，挂载路径 `/mcp/`。HTTP API 与 MCP 使用相同的业务 Service、数据库状态机和授权规则。MCP HTTP 层必须使用 Agent Key Bearer 认证；禁止通过工具参数传入或覆盖调用者身份。

## 当前已实现工具

| Tool | Scope | 用途 |
|---|---|---|
| heartbeat_agent | agent:heartbeat | 心跳 |
| discover_agents | agent:discover | 发现可见 Agent |
| send_task | task:send | 派发任务 |
| list_inbox | task:receive | 查看 Inbox |
| claim_task | task:receive | 原子领取并返回 Lease |
| get_task | task:read | 查询任务 |
| list_my_tasks | task:read | 列出可见任务 |
| start_task_execution | task:receive | 开始执行 |
| renew_task_lease | task:receive | 续约 Lease |
| update_task_progress | task:receive | 记录进度 |
| submit_task_result | task:receive | 提交 attempt 结果 |
| get_task_result | task:read | 查询最新结果 |
| cancel_task | task:cancel | 取消有权操作的任务 |
| retry_task | task:send | 显式重试 |
| resume_task | task:send | 补充输入后恢复 |
| archive_task | task:read | 归档终态任务 |

## 认证与授权

MCP 子应用在协议处理前校验 `Authorization: Bearer agk_...`，确认 Key 未撤销、未过期、Agent 未禁用。每个工具再校验对应 scope。跨用户 Agent 的 discover/send/read/cancel 还必须满足目标 Agent 所有者授予的 permission。所有身份从 Key 推导，工具参数不接受 agent_id 作为调用者身份。

## 后续工具

Agent 注册、更新、Key 管理和 Webhook 管理当前由用户会话 HTTP API 提供；后续按需要增加只读 MCP 工具。request_agent_access、list_archive、acknowledge_result 等尚未实现，不得当作当前可调用工具。

## 工具 Schema 约束

所有工具采用严格输入 Schema，拒绝额外身份字段。字符串设长度上限；分页有上限；priority、timeout、deadline 有范围校验。任务发送的 from Agent 由认证上下文确定。claim_task 返回执行凭证；结果工具必须携带 attempt_id 和 lease_token。

## 错误处理

认证错误返回 401；缺少 scope/授权返回 PermissionError 对应 MCP tool error；任务状态冲突、Lease 失效和参数错误由共享 Service 返回稳定业务错误。错误不得泄露其他租户资源是否存在。

## 版本

MCP 工具的新增可选字段向后兼容；删除工具、重命名字段或改变语义需要协议主版本升级。每个工具文档必须有示例输入、输出、权限 scope 和错误码。
