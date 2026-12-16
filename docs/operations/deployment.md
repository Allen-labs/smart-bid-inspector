# 部署说明

更新日期：2026-12-16。本文件覆盖本地运行、Docker 部署、生产部署要点、数据目录、备份与升级。密钥只通过环境变量或服务器 `.env` 提供，不写入代码、文档与日志。

## 1. 本地运行

要求 Python 3.12、Node.js 20 以上。

```bash
cp .env.example .env
# 填写 LLM_*（可选）与需要的检索源配置
python scripts/build.py
python scripts/start.py
python scripts/stop.py
```

- 默认监听 <http://127.0.0.1:8765>；可用 `--port` 或 `INSPECTOR_PORT` 调整。
- `scripts/start.py` 自动拉起进程内嵌 PostgreSQL 并探测连接；被强杀遗留的不接连接的数据库会在下次启动时自动重启。
- 本地数据默认位于 `data/`，包含上传原件、内嵌数据库、图库与模型缓存。

其他跨平台脚本：

| 脚本 | 作用 |
|---|---|
| `python scripts/dev.py` | 同时启动后端与前端开发服务器 |
| `python scripts/test.py` | 后端 Ruff + pytest + 用语与模板检查，前端构建（含类型检查） |
| `python scripts/backup.py [--out 目录]` | 打包数据库、上传文件与主密钥 |
| `python scripts/restore.py` | 从备份恢复 |
| `python scripts/reset_demo.py` | 停止服务后重置本地数据 |
| `python scripts/clean.py [--dry-run]` | 清理可重建缓存与 `data/tmp`，不触碰上传、知识、图、模型与数据库 |

## 2. Docker Compose（本地/单机）

```bash
cp .env.example .env
docker compose up -d --build
```

- 服务：`db`（pgvector/pgvector:pg16）与 `app`；`app` 暴露 `8765`。
- 数据卷：`inspector-db` 保存数据库，`inspector-data` 保存上传原件与缓存。
- 应用启动时自动执行数据库迁移与内置知识种子装载；健康检查：`GET /api/health`。

## 3. 生产部署

生产使用 `docker-compose.prod.yml` 与 `deploy/` 目录配置，线上地址 <https://bid.apihub.chat>。

### 3.1 组成

| 组件 | 作用 |
|---|---|
| `app` | FastAPI 应用与前端静态资源；根文件系统只读，数据卷可写；只绑 `127.0.0.1:8788->8765` |
| `db` | PostgreSQL + pgvector，仅在容器内网可达，带健康检查与资源限制 |
| `searxng` | 可选自建检索源，仅在 compose 内网可达；未启用时公开检索依赖其他已配置检索源 |
| 宿主机 nginx | 终止 TLS，将 `bid.apihub.chat` 转发到应用本机端口；证书与续期钩子由 `deploy/nginx/` 配置 |
| fail2ban | 登录失败封禁配置见 `deploy/fail2ban/` |

### 3.2 首次部署

```bash
cd /opt/smart-bid-inspector
cp deploy/.env.production.example .env
# 填写 POSTGRES_PASSWORD、INSPECTOR_SECRET_KEY、LLM_*、HF_ENDPOINT 等
chmod 600 .env
docker compose -f docker-compose.prod.yml up -d --build
```

- `POSTGRES_PASSWORD` 与 `INSPECTOR_SECRET_KEY` 为必填项，缺失时 compose 拒绝启动。
- 应用环境：`INSPECTOR_DEMO_MODE=false`、`INSPECTOR_COOKIE_SECURE=true`、`INSPECTOR_EXPOSE_DOCS=false`、`INSPECTOR_FIXTURES_ENABLED=false`、`INSPECTOR_TRUSTED_PROXIES=172.16.0.0/12,127.0.0.1,::1`。
- nginx 站点配置位于 `deploy/nginx/bid.apihub.chat.conf`，安装到宿主机站点目录并重载；证书续期后必须重载 nginx。
- 生产初始化管理员通过首次访问安装向导完成，不在代码或文档中保存默认密码。

### 3.3 更新与回滚

```bash
cd /opt/smart-bid-inspector
git fetch --all --prune
git checkout master
git pull --ff-only
docker compose -f docker-compose.prod.yml up -d --build
```

- 重建镜像期间服务会短暂中断；应用数据位于 Docker 卷，不受镜像更新影响。
- 升级前先备份数据库与数据卷；回滚时切回上一版本代码并重建，涉及破坏性迁移前必须单独评估。
- 更新后验证：`GET /api/health` 为 200、登录页正常、主功能可访问、容器状态健康、线上证书有效。

### 3.4 备份与恢复

```bash
docker compose -f docker-compose.prod.yml exec -T db \
  pg_dump -U inspector inspector | gzip > backup-$(date +%F).sql.gz

docker run --rm -v inspector-data:/data -v "$PWD":/out alpine \
  tar czf /out/data-$(date +%F).tar.gz -C /data .
```

建议纳入每日定时任务并保留至少 14 天；恢复前先在隔离环境验证备份可解压、可导入，恢复操作需明确授权。

## 4. 环境变量

| 变量 | 作用 | 备注 |
|---|---|---|
| `INSPECTOR_PORT` | 应用监听端口 | 默认 `8765` |
| `INSPECTOR_DATA_DIR` | 数据目录 | 容器内使用数据卷路径 |
| `INSPECTOR_DATABASE_URL` | PostgreSQL 连接地址 | 生产由 compose 注入容器内网地址 |
| `INSPECTOR_SECRET_KEY` | 会话签名与凭据加密主密钥 | 生产必填，丢失会导致已加密凭据不可解 |
| `INSPECTOR_DEMO_MODE` | 本地初始化模式 | 生产必须为 `false` |
| `INSPECTOR_COOKIE_SECURE` | Cookie Secure 标记 | 生产 `true` |
| `INSPECTOR_EXPOSE_DOCS` | 是否开放 `/docs` 与 OpenAPI | 生产 `false` |
| `INSPECTOR_FIXTURES_ENABLED` | 是否显示内置项目 | 生产 `false` |
| `INSPECTOR_TRUSTED_PROXIES` | 受信任代理地址段 | 生产按 compose 设置 |
| `INSPECTOR_KB_EMBEDDING` | 是否启用知识向量检索 | `1` 开启；`0` 只走关键词 |
| `INSPECTOR_SEARX_BASE_URL` | 自建 SearXNG 地址 | 为空时按已配置检索源能力判断 |
| `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` / `LLM_MODEL_BACKUP` | 模型网关 | 密钥只放 `.env` |
| `HF_ENDPOINT` / `HF_HOME` / `XDG_CACHE_HOME` | 嵌入模型下载与缓存 | 容器内缓存写入数据卷 |

## 5. 发布物与数据边界

- `release/` 保存可再生成的路演 PPT、PDF、视频与冻结 ZIP，被 `.gitignore` 忽略，只跟踪 `release/README.md`；不要把生成物提交到 Git。
- 生产上传原件、数据库与模型缓存不在仓库内；不要用 `scripts/clean.py` 或手工删除数据卷。
- 四组路演项目为构造材料；生产环境不启用 fixtures，不自动载入内置项目。

## 6. 部署检查清单

1. `.env` 权限为 600，未进入 Git；生产必填密钥已配置。
2. `docker compose -f docker-compose.prod.yml config` 校验通过。
3. 容器健康且 `/api/health` 返回 200；公网 HTTPS 登录页可用。
4. 数据库迁移已应用到当前版本；内置法规与规则种子装载成功。
5. 模型与检索源状态符合预期；未配置时页面如实显示原因。
6. 备份任务已设置，最近一次备份可验证恢复。
7. 前端构建产物由当前提交生成，无旧缓存或未提交改动上线。