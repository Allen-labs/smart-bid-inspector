# 慧眼识标 SmartBidInspector

招投标风险智能审查助手：招标方自用的招投标风险审查工具。一个项目对应一次招标，招标资料与各家投标文件分开管理；标前查采购文件的排他性条款，标中查多家投标文件的围标串标线索，每条结论都能回到原文。

## 快速开始

需要 Python 3.12、Node.js 20 以上（只构建前端时需要）、`uv`（推荐，没有也能用已装好依赖的 Python）。

```bash
# 1. 配置模型网关（可选；不配置时只执行规则检查）
cp .env.example .env      # Windows: copy .env.example .env
#    编辑 .env，填 LLM_API_KEY

# 2. 构建前端
python scripts/build.py

# 3. 启动（自动拉起内嵌数据库，并打开浏览器）
python scripts/start.py

# 4. 停止（让数据库正常收尾，不要直接关窗口）
python scripts/stop.py
```

Windows 上也可以双击 `scripts\start.bat`，它只是转发到同名的 Python 脚本。Linux 与 macOS 直接用上面的命令。

页面地址：<http://127.0.0.1:8765>

## 目录

```
smart-bid-inspector/
├─ backend/                 后端：FastAPI + SQLAlchemy + 内嵌 PostgreSQL（pgserver）
│  ├─ app/
│  │  ├─ api/               项目、投标人、材料、审查运行、复核、导出、健康检查
│  │  ├─ core/              配置、数据库生命周期、统一错误
│  │  ├─ inspection/        审查引擎：规则、模型研判、引文校验、标中比对、报告
│  │  ├─ pipeline/          解析（PDF/Word/Excel）与要求抽取
│  │  ├─ llm/               OpenAI 兼容的模型客户端
│  │  └─ schemas/           请求与响应模型
│  ├─ scripts/              探测模型能力、冒烟测试、对照测试样本
│  └─ tests/                自动化测试
├─ frontend/                前端：Vue 3 + TypeScript + Vite + Tailwind 4 + shadcn-vue
├─ packs/                   领域包：规则、词典（不在代码里写死）
├─ config/                  模型提供方与路由（不含密钥）
├─ scripts/                 跨平台入口：start / stop / build / test / dev
└─ testdata/                带标准答案的测试样本与生成脚本
```

## 现在能做什么

| 能力 | 状态 |
|---|---|
| 项目、投标人、材料管理（招标资料与每家投标文件分开） | 已实现 |
| 标前排他性审查：七类特征规则初筛 → 模型研判（事实、理由、其他解释、建议、摘录）→ 引文逐字校验 → 定级 | 已实现 |
| 标中围标串标分析：元数据、联系人、文本相似、图片感知哈希、混装、报价规律、上传 IP、制作机器码、加密锁、保证金账户 | 已实现 |
| 过程记录（含逐次模型调用明细）、复核（采纳／驳回／改判，带历史）、审核意见导出（Word／Excel／JSON，含封面、关联关系、复核记录、附录） | 已实现 |
| 健康检查与降级说明（模型不可用时只出规则结论并标注） | 已实现 |
| 在线阅读：PDF 页内渲染与证据坐标高亮、Word 与 Excel 在线预览 | 已实现 |
| 关系图谱：项目内「实体关系」页，Kuzu 图库 + NetworkX 连通块，按主体检索、重建、关系线索 | 已实现 |
| 实体关系服务：从投标人档案、外部事实、材料与线索抽实体连关系，推"被同一主体连起来的多家投标人" | 已实现 |
| 外部数据源与检索平台：15 个核验源、联网策略、凭据（密钥/账号两种）、离线快照、一键核验 | 已实现 |
| 知识库：法规/案例/手法/术语，多格式导入（pdf/docx/xlsx/csv/txt/md/html/json），引用带条款出处 | 已实现 |
| 智能体：pydantic-ai Agent + 5 个只读工具 + MCP 接入 + 技能开关 + 会话持久化 | 已实现 |
| OCR（扫描页识别）、用户与权限（八角色、权限点、会话管理） | 已实现 |
| 多组模型配置：界面按组管理提供方与模型、切换生效组、探连通、密钥掩码 | 已实现 |

> 完整的能力边界与逐条实现状态见 [`docs/需求清单与实现状态.md`](docs/需求清单与实现状态.md)，
> 那份文档记录每项"做了什么、实测结果、还差什么"。

## 配置

| 变量 | 说明 | 默认 |
|---|---|---|
| `INSPECTOR_PORT` | 服务端口 | 8765 |
| `INSPECTOR_DATA_DIR` | 数据目录（原文件、数据库） | `data/` |
| `INSPECTOR_DATABASE_URL` | 外部数据库地址；不设则用内嵌 PostgreSQL | 空 |
| `INSPECTOR_PGDATA` | 内嵌数据库的数据目录 | 自动选择 |
| `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` | 模型网关 | 见 `.env.example` |

密钥只放在 `.env`（已加入 `.gitignore`），不写进代码、配置、日志、文档与报告。

## 验证

```bash
python scripts/test.py                                   # 后端静态检查 + 测试，前端类型检查 + 打包
python testdata/build_testdata.py                        # 由真实招标/投标文件生成带答案的测试样本
python backend/scripts/acceptance.py                     # 按真实流程跑一遍并对照答案（推荐）
python testdata/build_demo_projects.py                   # 生成四组代表性演示项目
python testdata/install_demo_projects.py --base ... --user ... --password-file ...   # 装进运行中的环境
```

`acceptance.py` 走的是和人工操作完全一致的路径：登录 → 建项目 → 上传 → 跑审查 → 轮询 →
对照 `testdata/answers.yaml`，并验证复核留痕与三种导出格式。它会打印检出率、误报数、
引文可回查率、页码正确率；加 `--repeat 2` 还能算同一输入重跑的一致性。

`backend/scripts/check_testdata.py` 是老脚本，**不登录**，在启用了登录体系的当前版本里
会因 401 跑不通，请改用 `acceptance.py`。

## 安全与性能要点

- 只接受同源写操作；响应带 `X-Frame-Options`、`X-Content-Type-Options`、`Referrer-Policy`；接口不缓存。
- 上传按扩展名与大小校验，文件流式落盘、按内容哈希去重，存储路径由服务端生成，不采用用户提供的路径。
- 条款文本送模型前去掉控制字符并截断，提示词里声明它只是待审查的数据；模型输出的摘录必须逐字出现在原文里，否则退回规则摘录。
- 解析与模型调用都放到线程或限并发执行；表格识别不用神经网络版面分析（实测每页约 1 秒、占满所有核心），257 页的招标文件整份约 7 秒。
- 数据库由进程内 pgserver 拉起，退出时一并停止；被强杀后下次启动自动恢复，约半分钟。

## 常见问题

| 现象 | 处理 |
|---|---|
| 启动时提示“端口已被占用” | 已经在运行，直接打开页面；确实要再开一个用 `--port` |
| 页面打不开 | 先运行 `python scripts/build.py` 生成前端产物 |
| 启动后提示数据库正在恢复 | 上次没有正常退出，等半分钟；不要重复启动 |
| 演示时合上笔记本盖子 | 系统会进入待机，服务与数据库被冻结；演示时保持电源接通、不合盖 |
| 模型不可用 | 审查照常执行，结论标注“仅规则”，页面顶部显示“部分降级” |
