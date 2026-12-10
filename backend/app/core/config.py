"""配置。

约定：
- 普通配置来自环境变量（前缀 INSPECTOR_）或工程根目录的 .env；
- 密钥只从环境变量读，任何配置文件、日志、报告里都不许出现。
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]  # smart-bid-inspector/backend
REPO_DIR = BACKEND_DIR.parent  # 工程根目录
CONFIG_DIR = REPO_DIR / "config"
DATA_DIR = REPO_DIR / "data"
PACKS_DIR = REPO_DIR / "packs"
FRONTEND_DIST = REPO_DIR / "frontend" / "dist"
VERSION = "0.2.0"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="INSPECTOR_", env_file=REPO_DIR / ".env", extra="ignore")

    host: str = "127.0.0.1"
    port: int = 8765  # 8000 常被别的程序占用（本机上被 ssh 端口转发占用），所以默认用 8765
    data_dir: Path = DATA_DIR
    # 不填则在进程内拉起 pgserver；填了就连外部 PostgreSQL（两种形态 SQL 相同）
    database_url: str | None = None
    # 数据库数据目录。必须是纯英文路径；不填时自动选（见 core/db.py）
    pgdata_dir: Path | None = None
    # 访问模型与外部接口时使用的代理；不填则直连，不读系统代理
    http_proxy: str | None = None
    # 嵌入模型下载镜像。国内直连 HuggingFace 常常不通，默认走镜像；设 INSPECTOR_HF_ENDPOINT 可换或留空
    hf_endpoint: str | None = "https://hf-mirror.com"
    # 模型网关（OpenAI 兼容）。多个提供方的路由在 config/llm.yaml 里配
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    llm_model: str | None = None
    # 一份 PDF 最多 OCR 多少页扫描页（没有文本层的页）。逐页渲染 + 识别很慢，超出的页不识别
    ocr_max_pages: int = 20
    # 登录会话的有效时长（小时）；期间有操作会自动续期
    session_ttl_hours: int = 12
    # 反向代理（nginx）的地址或网段。只有来自这些来源的 X-Forwarded-* 才被采信，
    # 否则任何人都能伪造来源地址与 https 标记。多个用逗号分隔，支持 CIDR；* 表示全部采信（仅限内网自用）
    trusted_proxies: str = "127.0.0.1,::1"
    # Cookie 是否只走 HTTPS。不填时按请求实际协议判断（反代后面就是 https）；
    # 站点启用 HTTPS 后可设为 true，强制带 Secure
    cookie_secure: bool | None = None
    # 是否公开 /docs 与 /openapi.json。线上默认关闭：接口文档不需要给外部看
    expose_docs: bool = False
    # 是否启用前端内置的 6 个项目与内置总览。默认关：内置项目只给离线试用，
    # 界面只显示库里真实存在的项目；要用得显式设 INSPECTOR_FIXTURES_ENABLED=true
    fixtures_enabled: bool = False
    # 会话签名与凭据加密用的主密钥，只从环境变量读。不配时首次启动自动生成一份，存在数据目录下（不进版本管理）
    secret_key: str | None = None
    # 演示模式：登录页显示演示账号，示例项目可反复重置
    demo_mode: bool = False
    # 自建检索服务（SearXNG）地址，如 http://searxng:8080。留空不启用；
    # 配置了就优先于需要密钥的博查检索源（它是部署内的内网服务，免密钥）
    searx_base_url: str | None = None
    # 读取网页正文最多保留多少字：检索结果只是线索，够定位原文即可
    web_fetch_max_chars: int = 6000
    # 日志文件保留天数，按天滚动
    log_retention_days: int = 30


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def dotenv_values() -> dict[str, str]:
    """工程根目录 .env 里的键值。只读取，不修改系统环境变量。"""
    values: dict[str, str] = {}
    file = REPO_DIR / ".env"
    if file.exists():
        for line in file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                values[key.strip()] = value.strip().strip("\"'")
    return values


def resolve_env(name: str) -> str:
    """先看系统环境变量，再看 .env。"""
    return os.environ.get(name) or dotenv_values().get(name, "")
