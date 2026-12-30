# Docker Run 部署与运维

V1 使用 Dockerfile 构建镜像，使用 docker run 启动；不要求 Docker Compose。PostgreSQL 可由独立容器或外部托管数据库提供。生产环境推荐独立数据库容器/服务，数据库不映射公网端口。

## 构建

```bash
docker build -t agent-gateway:0.1.0 .
```

## 建立网络和数据库容器（示例）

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

实际镜像入口、环境变量名和迁移命令以实现发布时的 `.env.example`、CLI help 为准；此文档示例不得替代代码配置定义。

## Worker

```bash
docker run -d --name agent-gateway-worker \
  --network agent-gateway-net \
  --restart unless-stopped \
  -e DATABASE_URL='postgresql+psycopg://agent_gateway:...@agent-gateway-postgres:5432/agent_gateway' \
  -e APP_SECRET_KEY='与 Gateway 相同的密钥' \
  -v agent-gateway-data:/data \
  agent-gateway:0.1.0 python -m app.workers.main
```

Gateway 与 Worker 使用同一镜像，独立进程；可按负载扩展 Worker 数量。

## 初始化和迁移

部署前执行 Alembic migration；首次管理员通过一次性 CLI 初始化，不允许公开注册接口创建管理员。迁移必须可观测，失败时停止启动并提供明确日志。

## 持久化、备份和恢复

- PostgreSQL 数据卷定期备份。
- 附件目录独立备份，并与数据库备份保持一致性窗口。
- 定期执行恢复演练。
- 升级前备份，先迁移再切换应用版本；记录回滚步骤。
- 容器可销毁重建，数据不能依赖容器可写层。

## 生产检查

HTTPS 反向代理、请求体/上传限制、限流、非 root 用户、只读根文件系统（允许挂载数据目录）、健康检查、日志轮转、时钟同步、密钥轮换、数据库最小权限。仅暴露反向代理端口。
