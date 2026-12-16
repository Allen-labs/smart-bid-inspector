# 工具说明

本目录放跨模块的开发、检查与性能工具。脚本均从仓库根目录运行；个人密钥、账号密码只通过环境变量或命令行交互提供，不写入仓库。

## 1. 页面截图 `tools/shot.mjs`

用本机 Chrome 调试协议登录后按分辨率截图，同时报告控制台错误与横向溢出。需要 Node.js 20+ 与已安装的 Chrome。

```bash
# 密码通过环境变量提供（不写入脚本或截图）
export SBI_DEMO_PASSWORD=<本机验收密码>       # Git Bash
node tools/shot.mjs --base http://127.0.0.1:8765 overview@/
node tools/shot.mjs --base http://127.0.0.1:8765 --both analysis@/projects/<项目ID>/analysis
```

常用参数：`--both` 两档分辨率、`--full` 整页、`--dark` 深色、`--size 宽x高`、`--out 输出目录`、`--click 选择器`、`--no-login`、`--eval 表达式`。默认输出到 `data/tmp/shots`，属于可清理的临时产物。

## 2. 性能基线 `tools/perf-baseline.mjs`

测量本机 1440×900 下总览、分析、报告、对照四页的冷/热缓存首个主要内容呈现耗时、资源数与请求错误。不是生产环境或全文件处理性能认证。

```bash
export SBI_DEMO_PASSWORD=<本机验收密码>
node tools/perf-baseline.mjs --base http://127.0.0.1:8765 \
  --project-id <有已完成分析的项目ID> --runs 5 --out data/tmp/performance.json
```

项目 ID 也可通过 `SBI_PROJECT_ID` 传入；结果写入 `data/tmp/performance.json`。

## 3. 文档检查 `tools/check_docs.py`

递归检查仓库根 `README.md` 与 `docs/**/*.md`：文档一级标题、表格列数、相对链接/目录是否存在；跳过代码块与外部 URL。

```bash
python tools/check_docs.py
```

## 4. 本地临时产物

- 截图默认写入 `data/tmp/shots/`；性能结果默认 `data/tmp/performance.json`。
- `scripts/clean.py` 会清理 `data/tmp/` 与各类可重建缓存（`__pycache__`、`.pytest_cache`、`.ruff_cache`、`.vite`、构建临时目录），不会删除上传原件、数据库、知识库、图库与模型缓存。