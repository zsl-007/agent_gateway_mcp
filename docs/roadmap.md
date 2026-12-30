# V1 开发路线与验收

## 里程碑

- M0 工程基础、架构/协议/数据库文档、质量门禁。
- M1 用户注册登录、Agent、Agent Key、心跳。
- M2 Agent 发现、跨用户授权。
- M3 任务状态机、原子领取、Lease、attempt、结果、重试、归档。
- M4 Webhook 投递 Worker、签名、重试、SSRF 防护、Polling 兜底。
- M5 HTTP API、MCP Streamable HTTP、共享 Service。
- M6 附件和原生管理后台。
- M7 Dockerfile、docker run、迁移、备份恢复。
- M8 Hermes/Codex/WorkBuddy 联调和发布。

## 验收用例

1. 开放注册只创建普通用户；用户登录/登出成功。
2. 一个用户可创建多个 Agent；Agent Key 创建时只显示一次，撤销后失效。
3. 心跳能更新在线状态，超时变 offline，disabled 不被心跳恢复。
4. 默认私有 Agent 不可被其他用户发现；显式授权后可发现。
5. discover 授权不自动允许 send；未授权跨用户派发拒绝。
6. 并发两个 claim 请求，最多一个成功。
7. Lease 过期可重新领取；旧 attempt 不能提交覆盖新结果。
8. done、failed、needs_input 的结果校验正确。
9. 创建幂等请求不产生重复任务；不同 body 复用幂等键返回冲突。
10. Webhook 使用正确签名投递；错误签名、过期时间戳拒绝。
11. 同 event_id 重放不触发重复执行。
12. Webhook 失败按策略重试，最终失败进入可观测状态。
13. Webhook 不可达时 Polling 仍可完成任务。
14. Webhook SSRF 测试阻止 loopback/link-local/metadata 访问。
15. 附件权限隔离、路径穿越防护、容器重启数据不丢。
16. 管理后台按用户隔离资源；管理员清理任务有二次确认和审计。
17. Docker Run 部署可启动 Gateway/Worker/DB；升级和恢复文档可执行。

## 开发顺序

按 M0→M8 顺序推进。M1/M2 的认证和授权未通过测试前，不开放任务写接口。每个里程碑完成后更新 CHANGELOG、文档和本文件状态。
