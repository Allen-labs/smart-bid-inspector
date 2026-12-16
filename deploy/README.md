# 部署说明（bid.apihub.chat）

一台服务器上同时跑着 `apihub.chat`（OpenClaw）与本站，两者共用宿主机的 nginx，
各自一个 server 块，互不干扰。本站的应用跑在 Docker 里，生产 compose 只绑定本机 `127.0.0.1:8788` 转发到容器 `8765`，外部只能经 nginx 的 443 进来。完整部署与运维说明见 [`../docs/operations/deployment.md`](../docs/operations/deployment.md)。

## 目录

| 路径 | 作用 |
| --- | --- |
| `/opt/smart-bid-inspector` | 代码（从 git bundle 或 GitHub 克隆） |
| `/opt/smart-bid-inspector/.env` | 生产环境变量，权限 600，不进版本管理 |
| `/etc/nginx/sites-enabled/bid.apihub.chat.conf` | 本站的 server 块 |
| `/etc/letsencrypt/live/apihub.chat/` | 共用证书（含 www） |
| Docker 卷 `inspector-db` / `inspector-data` | 数据库与运行数据 |

## 首次部署

```bash
cd /opt/smart-bid-inspector
cp deploy/.env.production.example .env
# 填入 POSTGRES_PASSWORD、INSPECTOR_SECRET_KEY、LLM_*（密钥只写在这里）
chmod 600 .env
docker compose -f docker-compose.prod.yml up -d --build
```

装 nginx 站点配置：

```bash
install -m 644 deploy/nginx/bid.apihub.chat.conf /etc/nginx/sites-available/bid.apihub.chat.conf
ln -sf /etc/nginx/sites-available/bid.apihub.chat.conf /etc/nginx/sites-enabled/bid.apihub.chat.conf
nginx -t && systemctl reload nginx
```

## 更新

```bash
cd /opt/smart-bid-inspector
git pull            # 或重新导入 bundle
docker compose -f docker-compose.prod.yml up -d --build
```

重建镜像期间服务会中断十几秒到几分钟（取决于依赖是否要重装）。数据在卷里，不受影响。

## 证书

用 certbot 现有那张 `apihub.chat` 证书，`bid.apihub.chat` 已在 san 里（或用 `-d` 扩展）。
续期后必须重载 nginx，否则线上继续用旧证书——2026-12 线上 HTTPS 过期就是这个原因。
部署钩子已装好：

```bash
ls /etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh
certbot renew --dry-run
```

## 安全基线

- 应用只监听本机回环（生产 compose 为 `127.0.0.1:8788->8765`），数据库不映射端口；
- Cookie：HttpOnly、SameSite=Strict、HTTPS 下带 Secure；
- 登录有失败次数限制与锁定；会话在库里只存令牌哈希；
- `/docs`、`/openapi.json` 生产关闭（`INSPECTOR_EXPOSE_DOCS=false`）；
- 后端只采信来自 `172.16.0.0/12`（docker 网桥）的 `X-Forwarded-*`；
- nginx：TLS 1.2/1.3、HSTS、OCSP stapling、隐藏版本号、限速限连接、100 MB 上传上限。

## 备份

```bash
docker compose -f docker-compose.prod.yml exec -T db pg_dump -U inspector inspector | gzip > backup-$(date +%F).sql.gz
docker run --rm -v inspector-data:/data -v "$PWD":/out alpine tar czf /out/data-$(date +%F).tar.gz -C /data .
```

建议放进 crontab 每天跑，保留 14 天。
