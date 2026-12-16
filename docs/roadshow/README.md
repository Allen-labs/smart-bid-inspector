# 路演工具链与冻结交付

更新日期：2026-12-16。

## 1. 唯一事实源

- 唯一路演事实快照：`tools/roadshow/evidence_snapshot.json`。
- 陈述与证据映射：`tools/roadshow/claims_register.json`。
- 当前冻结交付目录：`release/2026-12-16/`（由 `.gitignore` 忽略，不进入 Git）。
- 路演工具：`tools/roadshow/`；四组构造材料唯一来源：`testdata/roadshow/`。

任何页面、PPT、讲稿或 Q&A 中的数字与状态必须来自快照与 claims 登记，不能手工另写一套。状态分三态：当前已验证、依赖条件、规划（未实现），并在主稿与技术附录中明确标识。

## 2. 工具链

| 工具 | 作用 |
|---|---|
| `collect_frozen_evidence.py` | 从本机已运行项目离线采集四组 run/report/trace/export、导出文件、输入哈希、截图映射、性能与能力清单，写入 `tools/roadshow/offline/manifest.json` |
| `prepare_evidence.py` | 校验离线证据、生成截图映射与事实快照；要求精确匹配、不读取旧数字补齐；默认只允许输出到 `tools/roadshow` |
| `build_deck_final.py` | 生成 12 页主路演 PPT，数据全部来自快照 |
| `build_technical_appendix.py` | 生成 11 页技术证据附录 PPT |
| `build_roadshow_docs.py` | 生成逐页讲稿、12/5 分钟脚本、Q&A、故障预案、彩排表、离线故事板说明与环境清单 |
| `build_storyboard.py` | 生成静态故事板 PDF |
| `freeze_roadshow.py` | 按白名单打包证据、PPT、PDF、视频与文档，计算哈希并生成 manifest 与 ZIP |
| `qa_roadshow.py` | 校验母版、字号、备注、三态标识、PDF、链接与哈希；支持 `--kind main/appendix` 与包级检查 |
| `roadshow_evidence.py`、`deck_common.py`、`roadshow_content.py` | 共享证据契约、模板继承与排版工具 |
| `tests/` | 工具链自动化测试（证据校验、构建 QA、打包） |

### 母版规则

主路演与技术附录都必须使用带 INESA 标志的 `竞赛前提示事项.pptx` 母版。工具按 `roadshow_evidence.MASTER` 从仓库目录上两级只读引用母版，并用 `master_baseline.json` 中的 SHA-256 校验母版未被替换或修改；不得切换主题、改动母版或把母版复制进仓库。母版文件不属于仓库内容。

## 3. 重建流程

在仓库根目录依次执行（先确保本机后端服务与四个已完成运行可用）：

1. 采集离线证据并更新性能测点：`collect_frozen_evidence.py`（需要 `SBI_DEMO_PASSWORD` 与四组运行 ID）。
2. 校验证据并生成快照：`prepare_evidence.py --input-dir <离线证据目录> --output-dir tools/roadshow --replace`。
3. 构建主路演、技术附录与配套文档：`build_deck_final.py`、`build_technical_appendix.py`、`build_roadshow_docs.py`。
4. 生成静态故事板：`build_storyboard.py`。
5. 冻结打包：`freeze_roadshow.py --package-dir release/<新日期>`。
6. 质量检查：`qa_roadshow.py --kind main`、`--kind appendix` 与包级检查，确认全部 PASS。
7. 将四组构造材料同步到冻结包并保留 ZIP 与 `SHA256SUMS`；不要手工修改已冻结文件。

更新口径时必须生成新的日期目录与新的证据编号；旧冻结目录只读保留。

## 4. 当前冻结交付内容

`release/2026-12-16/` 包含：

- `01-路演文档/`：逐页讲稿、12 分钟脚本、5 分钟脚本、Q&A、故障预案、彩排表、离线故事板说明、环境清单。
- `02-主路演/`：12 页主路演 PPT/PDF 与逐页预览。
- `03-技术附录/`：11 页技术证据附录 PPT/PDF。
- `04-证据/`：事实快照、claims 登记与内容寻址截图。
- `05-证据与实测/`：页面性能测点与四组案例的 run/report/trace/export 及实际导出报告。
- `06-离线演示/`：完整操作与 90 秒备用视频（WebM/MP4）与静态故事板 PDF。
- `07-演示材料/`：四组构造材料。
- `manifest.json`、`SHA256SUMS`、`慧眼识标-演示包-路演冻结版.zip` 与 `README.md`。

## 5. 边界与 QA 要求

- 不得虚构已实现或已验证的能力、数据、结果、检索或导出；规划项只能标注为规划，不能写成当前已实测。
- 主案例照明养护为真实模型运行；其余三组为纯规则模式；四组均在离线条件下完成，公开网页 0 请求。
- 扫描件 OCR、公开检索依赖检索源与人工确认、外部企业数据依赖导入或已核验事实，均作为依赖条件说明。
- QA 必须验证：母版 SHA、字号范围、备注完整性、三态标签、链接可解析、PDF 文件签名与 Content-Type、冻结文件哈希；任一失败即不得交付。