# Docker Run 部署与运维

V1 使用 Dockerfile 构建镜像，使用 docker run 启动；不要求 Docker Compose。PostgreSQL 可由独立容器或外部托管数据库提供。

## 构建

```bash
docker build -t agent-gateway:0.1.0 .
```

## 建立网络和数据库

```bash
docker network create agent-gateway-net
docker volume create agent-gateway-pgdata
docker volume create agent-gateway-data

docker run -d --name agent-gateway-postgres \
  --network agent-gateway-net \
  --restart unless-stopped \
  -e POSTGRES_DB=agent_gateway \
  -e POSTGRES_USER=agent_gateway \
  -e POSTGRES_PASSWORD='replace-with-secret' \
  -v agent-gateway-pgdata:/var/lib/postgresql/data \
  postgres:16
```

生产环境必须使用 secret 管理方式提供密码，不要将真实密码写入 shell history 或文档。

## Gateway

```bash
docker run -d --name agent-gateway \
  --network agent-gateway-net \
  --restart unless-stopped \
  -p 127.0.0.1:8000:8000 \
  -e DATABASE_URL='postgresql+psycopg://agent_gateway:...@agent-gateway-postgres:5432/agent_gateway' \
  -e APP_SECRET_KEY='replace-with-long-random-secret' \
  -e STORAGE_PATH=/data/attachments \
  -v agent-gateway-data:/data \
  agent-gateway:0.1.0
```

Gateway 入口默认执行 `alembic upgrade head`，迁移失败时容器启动失败。首次启动前应先备份数据库。

## 初始化系统管理员

公开注册只创建普通用户。首次创建系统管理员时，通过安全 secret 注入一次性环境变量：

```bash
docker run --rm --network agent-gateway-net \
  -e DATABASE_URL='postgresql+psycopg://agent_gateway:...@agent-gateway-postgres:5432/agent_gateway' \
  -e APP_SECRET_KEY='与 Gateway 相同的密钥' \
  -e BOOTSTRAP_ADMIN_USERNAME='admin' \
  -e BOOTSTRAP_ADMIN_PASSWORD='一次性设置的强密码' \
  agent-gateway:0.1.0 python -m app.scripts.bootstrap_admin
```

不要将管理员密码写入镜像、Git 或长期环境文件。此命令会创建或重置指定账户的管理员角色和密码。

## Worker

Worker 使用同一镜像，单独运行 Webhook 投递进程。它必须使用与 Gateway 相同的数据库、APP_SECRET_KEY 和数据卷：

```bash
docker run -d --name agent-gateway-worker \
  --network agent-gateway-net \
  --restart unless-stopped \
  -e RUN_MIGRATIONS=0 \
  -e DATABASE_URL='postgresql+psycopg://agent_gateway:...@agent-gateway-postgres:5432/agent_gateway' \
  -e APP_SECRET_KEY='与 Gateway 相同的密钥' \
  -e WEBHOOK_WORKER_POLL_SECONDS=2 \
  -v agent-gateway-data:/data \
  agent-gateway:0.1.0 python -m app.workers.main
```

只有 Gateway 负责执行数据库迁移，避免多个 Worker 容器同时运行 Alembic。Worker 可横向扩容，使用数据库 `FOR UPDATE SKIP LOCKED` 竞争领取投递记录。

## 持久化、备份和恢复

仓库提供 `scripts/backup_postgres.sh`、`scripts/restore_postgres.sh`、`scripts/backup_storage.sh`、`scripts/restore_storage.sh`。这些脚本使用 PostgreSQL 标准工具和 tar，不绑定 Docker Compose。

PostgreSQL 备份示例（在有 pg_dump 的运维主机执行）：

```bash
export PGHOST=database.example.internal PGPORT=5432 PGDATABASE=agent_gateway PGUSER=agent_gateway
export PGPASSWORD='从 Secret Manager 注入'
export BACKUP_DIR=/srv/backups/agent-gateway
sh scripts/backup_postgres.sh
```

附件卷备份示例（在 Gateway/Worker 数据卷挂载主机执行）：

```bash
export STORAGE_PATH=/srv/agent-gateway-data
export BACKUP_DIR=/srv/backups/agent-gateway
sh scripts/backup_storage.sh
```

恢复前停止 Gateway 和 Worker，确保数据库与附件备份来自同一时间窗口。恢复 PostgreSQL 需设置 `CONFIRM_RESTORE=YES`；恢复附件目录要求目标目录为空。恢复完成后检查 SHA-256、启动 Gateway/Worker，并抽样下载历史附件。恢复脚本会校验存在的 checksum 文件。

- PostgreSQL 数据卷定期备份。
- 附件目录独立备份，并与数据库备份保持一致性窗口。
- 定期执行恢复演练。
- 升级前备份，记录迁移结果和回滚步骤。
- 容器可销毁重建，数据不能依赖容器可写层。

## 生产检查

HTTPS 反向代理、请求体/上传限制、限流、非 root 用户、只读根文件系统（允许挂载数据目录）、健康检查、日志轮转、时钟同步、密钥轮换、数据库最小权限。仅暴露反向代理端口。

Webhook Worker 访问外部目标时，部署层还必须配置出站网络策略，阻止访问 loopback、私网、link-local、云元数据地址及内部管理网段。应用层会验证 URL、解析地址并禁用 HTTP 重定向，但不能代替网络层 egress 防护。
