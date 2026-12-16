# 慧眼识标 · 招投标围标串标智能风险分析系统

面向招标人与监管场景的本地化分析系统。一个项目对应一次招标，招标资料与各家投标文件分开管理；系统通过规则库、知识库、实体关系与智能体协同分析，把标前排他性条款和标中围标串标线索整理成可回查、可复核、可导出的风险分析报告。

系统中的输出统一称为**线索**，不替代招标人、评标委员会或行政监督部门的认定结论。每条线索保留原件页码、版面坐标与逐字摘录，每句模型推理需引用线索编号并通过引文校验；人工复核结果与分析过程进入报告和全链路留痕。

## 核心能力

| 能力 | 当前口径 |
|---|---|
| 标前分析 | 35 条规则，覆盖七类排他性特征；提取招标条款、规则初筛、模型逐条意见与原文校验 |
| 标中分析 | 20 条规则，覆盖八项围标串标特征、主体关联、报价规律、历史共同参投等线索 |
| 规则库 | 55 条登记：54 条自动执行 + 1 条人工核验（B7-01）；支持启停与强度调整，改动在下一次分析生效并留痕 |
| 知识库 | 九个集合（项目文档、企业资料、内部制度、法规、规则、标准、范例、案例、术语）、三层范围（公用/领域/项目）；内置 19 部法规、115 条原文 |
| 实体图谱 | 基于已核验的企业快照或外部事实构建股权、人员、地址等关系；未核实的公开网页候选不进入图谱与评级 |
| 智能体 | 流式对话、项目上下文、只读工具、会话持久化、MCP 与技能配置；逐条意见与项目级研判均要求引用依据 |
| 公开检索 | 已实现检索源状态检查、按投标人查询与刷新计划；依赖自建 SearXNG 或博查等检索源及项目联网配置，结果仅作未核实候选 |
| 证据对照 | 招标与投标左右原文对照、虚拟红框、连线定位、全屏、2–3 家投标文件并排查看 |
| 报告与留痕 | 网页报告、Word、Excel、PDF 四种形态；六环全链路追踪与人工复核记录 |
| 多格式解析 | 支持 PDF、DOCX、XLSX、CSV、TXT、MD、HTML、HTM、JSON 共 9 类扩展名，保留页码、表格与文档属性 |

逐项状态、依赖条件与未实现边界见 [`docs/product/implementation-status.md`](docs/product/implementation-status.md)。

## 快速开始

环境要求：Python 3.12、Node.js 20 以上。可选 `uv` 用于创建后端虚拟环境；Windows 上建议保持仓库路径与虚拟环境路径不含中文。

```bash
# 1. 配置本地环境变量（不配置模型也可启动，此时仅执行规则分析）
cp .env.example .env          # Windows: copy .env.example .env
# 编辑 .env，按需填写 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL

# 2. 构建前端
python scripts/build.py

# 3. 启动（自动拉起内嵌 PostgreSQL，并打开页面）
python scripts/start.py

# 4. 停止（让内嵌数据库正常收尾）
python scripts/stop.py
```

默认页面：<http://127.0.0.1:8765>。Windows 也可使用 `scripts\start.bat` 等封装。

线上地址：<https://bid.apihub.chat>。

## 目录结构

```text
.
├─ backend/                  FastAPI 后端、数据库迁移、测试与运维脚本
│  ├─ app/                   认证权限、项目材料、分析引擎、知识库、实体、外部检索、报告与智能体
│  ├─ migrations/            带版本号的 SQL 迁移（当前至 050）
│  ├─ scripts/               冒烟、验收、用语守卫、模板引用检查等脚本
│  └─ tests/                 后端自动化测试
├─ frontend/                 Vue 3 + TypeScript + Vite + Tailwind + shadcn-vue
│  ├─ src/                   页面、组件、数据访问、类型与样式令牌
│  └─ tests/                 前端单元测试（Vitest）
├─ config/                   模型提供方与路由配置（不含密钥）
├─ packs/                    领域包：规则与词典
├─ deploy/                   生产部署配置：nginx、SearXNG、环境变量模板
├─ docs/                     产品、架构、运维与路演文档
├─ scripts/                  跨平台入口：start / stop / build / test / dev / backup / restore / clean
├─ testdata/                 自动化测试样本与四组路演构造材料
├─ tools/                    性能与截图工具、文档检查、roadshow 路演工具链
├─ release/                  可再生成的路演交付物（Git 忽略，仅保留 README）
├─ Dockerfile
├─ docker-compose.yml
├─ docker-compose.prod.yml
└─ .env.example
```

## 分析链路与开关

一次分析从材料解析开始，依次经过规则比对、外部事实与知识召回、模型逐条意见、判定表定级、项目归纳、输出前自查与人工复核，全过程记录为 RunStep 与六环追踪。

项目设置提供四个相互独立的开关：

- **规则分析**：执行规则库自动规则（54 条），是模型逐条意见的输入底座。
- **模型逐条意见与项目研判**：为候选线索给出支持/推翻/存疑意见；关闭后不调用模型，仅保留规则结果。
- **知识召回**：按规则依据中的法规名称与条款做精确召回；关闭后不执行知识检索。
- **项目联网策略**：控制公开网页检索；项目离线时零请求，并记为跳过。

“规则关 + 模型开”会被明确拒绝，避免模型在没有规则候选时脱离底座自由发挥。每次运行会把本次开关固化到 `summary.switches`，历史运行不受后续设置变化影响。

## 配置

| 变量 | 说明 | 默认 |
|---|---|---|
| `INSPECTOR_PORT` | 本地服务端口 | `8765` |
| `INSPECTOR_DATA_DIR` | 上传原件、数据库与运行数据目录 | `data/` |
| `INSPECTOR_DATABASE_URL` | 外部 PostgreSQL 地址；不设则使用内嵌数据库 | 空 |
| `INSPECTOR_DEMO_MODE` | 本地初始化模式；生产环境必须为 `false` | 本地 `true` |
| `INSPECTOR_KB_EMBEDDING` | 是否启用语义检索向量 | `1` |
| `INSPECTOR_SEARX_BASE_URL` | 自建 SearXNG 地址 | 空 |
| `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` | 兼容 OpenAI 接口的模型配置 | 见 `.env.example` |
| `SBI_DEMO_PASSWORD` | 本机验收脚本使用的登录密码（仅环境变量，不写入仓库） | 空 |

密钥只放在 `.env` 或部署环境变量中，不进入代码、配置、日志、文档与报告；接口对外只显示掩码。

## 验证

```bash
python scripts/test.py                                  # 后端 Ruff + pytest，前端类型检查与构建
python backend/scripts/check_copy.py                    # 用语检查：失败必须为 0
python backend/scripts/check_template_refs.py           # 前端模板引用检查
python tools/check_docs.py                              # 文档链接与结构检查
cd frontend && npm test                                 # 前端 Vitest
python -m pytest tools/roadshow/tests                   # 路演工具链自测（环境需含 python-pptx、Pillow 等依赖）
```

更完整的验收与路演前检查见 [`docs/operations/demo-runbook.md`](docs/operations/demo-runbook.md)。

## 文档导航

- 文档总索引：[`docs/README.md`](docs/README.md)
- 产品与需求：[`docs/product/implementation-status.md`](docs/product/implementation-status.md)、[`docs/product/requirements-traceability.md`](docs/product/requirements-traceability.md)
- 架构与契约：[`docs/architecture/overview.md`](docs/architecture/overview.md)、[`docs/architecture/interface-and-data-contract.md`](docs/architecture/interface-and-data-contract.md)
- 部署与排障：[`docs/operations/deployment.md`](docs/operations/deployment.md)、[`docs/operations/troubleshooting.md`](docs/operations/troubleshooting.md)
- 路演交付：[`docs/roadshow/README.md`](docs/roadshow/README.md)

## 安全与边界

- 所有写操作校验同源与会话；生产环境关闭接口文档，Cookie 使用 HttpOnly、SameSite 与 Secure；登录有失败锁定。
- 上传文件按扩展名、数量与大小校验，流式落盘并按内容哈希去重，存储路径由服务端生成。
- 模型引文必须逐字出现在原文中，否则不采用模型意见、不改变等级；知识召回严格匹配法规名称与条款，无命中不返回无关条文。
- 来源为公开网页的结果只保存为未核实候选，未经人工确认不得写入外部事实，也不参与实体图谱与风险等级计算。
- 四组路演材料为构造数据，用于验证系统在四类典型场景下的行为，不代表客户生产案例；未经过第三方准确率评测，不对外宣称准确率数字。