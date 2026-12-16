# 文档索引

本目录是系统现行文档的唯一入口。所有活跃文档与代码口径保持一致；已经冻结的路演交付物放在 `release/`，由路演工具链生成，不手工修改。

## 产品

| 文档 | 内容 |
|---|---|
| [`product/implementation-status.md`](product/implementation-status.md) | 唯一能力状态源：已验证、依赖条件、规划与边界 |
| [`product/requirements-traceability.md`](product/requirements-traceability.md) | 标前七项、标中八项需求与规则、入口、报告的对应关系 |
| [`product/competitive-analysis.md`](product/competitive-analysis.md) | 与公开同类产品及方法的维度对比 |
| [`product/demo-datasets.md`](product/demo-datasets.md) | 四组代表性项目的构造目的、预期与实测口径 |

## 架构

| 文档 | 内容 |
|---|---|
| [`architecture/overview.md`](architecture/overview.md) | 模块边界、数据存储、分析链路、开关与关键不变量 |
| [`architecture/interface-and-data-contract.md`](architecture/interface-and-data-contract.md) | 路由、权限、接口、数据表、迁移、前端约定与模块接入点 |

## 运维

| 文档 | 内容 |
|---|---|
| [`operations/deployment.md`](operations/deployment.md) | 本地与 Docker/生产部署、配置、数据卷、备份与升级 |
| [`operations/troubleshooting.md`](operations/troubleshooting.md) | 启动、数据库、模型、检索源、解析、导出与测试排障 |
| [`operations/demo-runbook.md`](operations/demo-runbook.md) | 路演前准备、现场流程、离线兜底与验收清单 |

## 路演与发布物

| 文档 | 内容 |
|---|---|
| [`roadshow/README.md`](roadshow/README.md) | 路演工具链、证据快照、冻结包与 QA 规则 |
| [`../release/README.md`](../release/README.md) | `release/` 目录规则与重建方式（此文件进入版本库） |
| [`../tools/README.md`](../tools/README.md) | 截图、性能、文档检查与路演工具使用说明 |
| [`../backend/scripts/README.md`](../backend/scripts/README.md) | 后端脚本用法 |

## 统一口径

- 规则：55 条登记，标前 35 条、标中 20 条；54 条自动执行，B7-01 仅人工核验。
- 知识：九个集合、三层范围；内置 19 部法规、115 条原文。
- 上传格式：PDF、DOCX、XLSX、CSV、TXT、MD、HTML、HTM、JSON，共 9 类扩展名。
- 公开检索：能力已实现，依赖检索源与项目联网配置；结果只作未核实候选。
- 路演数据唯一事实源：`tools/roadshow/evidence_snapshot.json`。
- 术语：输出称“线索”，人工处理称“复核”，外部查询称“检索”，汇总页称“总览”，等级称“风险等级”，项目参与方称“投标人”，聚合结果称“关联组”。