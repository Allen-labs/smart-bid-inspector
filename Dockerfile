# 慧眼识标容器镜像：前端构建 + 后端运行环境。
# 数据库用 compose 里的 PostgreSQL（带 pgvector）；也可以不设 INSPECTOR_DATABASE_URL，
# 让 pgserver 在容器内自己拉起（数据目录必须是纯英文路径，且容器不能以 root 运行）。

# ── 前端构建 ──
FROM node:22-alpine AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ── 后端运行环境 ──
FROM python:3.12-slim AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PIP_NO_CACHE_DIR=1 \
    INSPECTOR_DATA_DIR=/var/lib/inspector \
    INSPECTOR_PGDATA=/var/lib/inspector/pgdata \
    INSPECTOR_HOST=0.0.0.0 \
    INSPECTOR_PORT=8765

# 文字识别与 PDF 渲染需要的系统库；中文字体让导出的图片与 PDF 里的中文不变成方块
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 fonts-noto-cjk curl \
    && rm -rf /var/lib/apt/lists/*

# PostgreSQL 不允许以 root 运行：建一个普通用户
RUN useradd --create-home --uid 10001 inspector && mkdir -p /var/lib/inspector && chown -R inspector:inspector /var/lib/inspector

WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./backend/
RUN pip install --no-cache-dir ./backend

COPY backend/ ./backend/
COPY config/ ./config/
COPY packs/ ./packs/
COPY scripts/ ./scripts/
COPY testdata/ ./testdata/
COPY --from=frontend /build/dist/ ./frontend/dist/

RUN chown -R inspector:inspector /app
USER inspector

EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8765/api/health || exit 1

WORKDIR /app/backend
CMD ["python", "-m", "app"]
