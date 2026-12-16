# 接口与数据契约

更新日期：2026-12-16。本文件描述当前后端路由、权限、主要数据表、迁移与前端约定，是模块间协作的统一口径。

## 1. 通用约定

- 所有接口以 `/api` 为前缀；除健康检查、认证初始化/登录与能力开关外，均要求有效会话 Cookie。
- 写操作校验同源（Origin/Referer 与 Host 一致）；响应带 `X-Frame-Options`、`X-Content-Type-Options`、`Referrer-Policy` 与禁止缓存头。
- 会话 Cookie 为 HttpOnly、SameSite=Strict，生产 HTTPS 下带 Secure；登录失败有限制与锁定；数据库只保存令牌哈希。
- 错误体统一为 `{ "detail": "给人看的中文说明", "detail_code": "可选错误码" }`；业务冲突返回 409，非法参数 422，未登录 401，无权限 403。
- 列表接口使用分页参数 `page` / `page_size`，返回 `{ items, total, page, page_size }` 结构；具体页码上限以路由为准。
- 上传文件流式落盘，按扩展名、大小与内容校验，存储路径由服务端生成；同名内容按 SHA-256 去重并保留版本。
- 时间统一使用 UTC ISO 8601 字符串；数据库时间列带时区。

## 2. 角色、权限点与数据范围

### 2.1 角色

| 角色代码 | 名称 | 说明 |
|---|---|---|
| `owner` | 项目负责人 | 建项目、配置、上传、开始分析、复核、查看全部、导出 |
| `operator` | 经办人 | 上传材料、开始分析、查看结果、初判、导出 |
| `reviewer` | 复核人 | 复核线索（确认、排除、记待核），导出 |
| `legal` | 法务 | 复核、改判、规则与法规维护、审计查看 |
| `leader` | 领导 | 查看总览与报告，数据脱敏 |
| `rule_maintainer` | 规则维护人 | 规则库、法规库维护 |
| `admin` | 系统管理员 | 用户、角色、检索源、审计与系统管理 |
| `guest` | 访客 | 只读且脱敏，仅可查看被授权项目 |

### 2.2 权限矩阵

权限点与角色矩阵定义在 `backend/app/auth/permissions.py`：`project.create`、`project.configure`、`material.upload`、`run.start`、`finding.view`、`finding.review`、`finding.regrade`、`report.export`、`report.export_raw`、`requirement.edit`、`rule.maintain`、`external.configure`、`member.manage`、`user.manage`、`audit.view`、`notification.configure`。

- `leader`、`guest` 为脱敏角色：敏感字段在响应序列化时脱敏；原始导出需要 `report.export_raw` 并经过双人复核。
- `operator`、`reviewer` 仅能访问自己作为成员的项目；`guest` 仅可访问被授权项目。
- 路由与权限点的对应集中在 `backend/app/auth/route_permissions.py`；未登记的新路由默认“登录即可”，写接口必须在表中显式登记权限点。

### 2.3 双人复核

改判、查看原始导出等高影响操作通过审批流程完成：提交人在 `POST /api/approvals` 发起申请并写明原因，具备权限的第二人在 `POST /api/approvals/{approval_id}/approve` 确认后才生效。审批结果写入线索历史与审计记录。

## 3. 接口清单

### 3.1 认证、用户、角色

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查（公开）；返回服务、数据库、迁移与向量能力状态 |
| GET | `/api/auth/state` | 是否已初始化、是否已登录 |
| POST | `/api/auth/setup` | 首次初始化管理员（仅未初始化时可用） |
| POST | `/api/auth/login` | 登录，成功写入会话 Cookie |
| POST | `/api/auth/logout` | 退出并注销当前会话 |
| GET/PUT | `/api/auth/me` | 当前用户信息 / 修改个人信息与密码 |
| GET/PUT | `/api/auth/sso` | 单点登录配置（需 `user.manage`） |
| GET/DELETE | `/api/auth/sessions` | 查看 / 注销自己的会话 |
| GET/POST/PUT | `/api/users`、`/api/users/{user_id}` | 用户管理（需 `user.manage`） |
| GET | `/api/roles` | 角色与权限矩阵 |
| PUT | `/api/roles/{code}/permissions` | 调整角色权限（需 `user.manage`） |
| GET | `/api/audit` | 审计记录（需 `audit.view`） |

### 3.2 项目、投标人、材料、成员与审批

| 方法 | 路径 | 说明 |
|---|---|---|
| GET/POST | `/api/projects` | 项目分页列表 / 新建项目；支持按名称、阶段、行业、分组筛选 |
| GET | `/api/projects/stats` | 项目统计摘要 |
| GET/PATCH/DELETE | `/api/projects/{project_id}` | 项目详情 / 编辑（含四个开关） / 删除（级联清理材料、运行与分析） |
| GET/POST | `/api/projects/{project_id}/bidders` | 投标人列表 / 新建；`POST .../bidders/batch` 批量新建 |
| PUT/DELETE | `/api/bidders/{bidder_id}` | 编辑、删除投标人 |
| GET/POST | `/api/projects/{project_id}/documents` | 材料列表 / 上传；`PATCH/DELETE .../documents/{document_id}` 修改标题、归属、替换版本、删除 |
| GET | `/api/documents/{document_id}/file` | 原件下载/预览（按权限校验） |
| GET | `/api/documents/{document_id}/content` | 解析后的结构化内容、页码与版面信息 |
| GET | `/api/projects/{project_id}/compare` | 原文对照数据：支持招标—投标、多家投标并排的文本与属性 |
| GET/POST | `/api/projects/{project_id}/members` | 项目成员列表 / 添加；`DELETE .../members/{user_id}` 移除 |
| GET/POST | `/api/approvals` | 审批列表 / 提交申请 |
| POST | `/api/approvals/{approval_id}/approve` | 第二人确认 |

### 3.3 分析运行、线索、报告与导出

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/projects/{project_id}/runs` | 发起分析；请求体含阶段 `pre` 或 `mid`；规则关+模型开返回 422 |
| GET | `/api/projects/{project_id}/runs` | 项目运行列表 |
| GET | `/api/runs` | 最近运行列表 |
| GET | `/api/runs/{run_id}` | 运行详情、线索、摘要、开关快照 |
| GET | `/api/runs/{run_id}/graph` | 本次运行的关联图数据 |
| GET | `/api/runs/{run_id}/process` | 运行过程视图（步骤与事件聚合） |
| GET | `/api/runs/{run_id}/trace` | 六环全链路追踪 |
| GET | `/api/runs/{run_id}/excluded` | 被剔除或未采用的候选与原因 |
| GET | `/api/runs/{run_id}/events` | SSE 过程事件流 |
| POST | `/api/runs/{run_id}/cancel` | 取消运行 |
| POST | `/api/runs/{run_id}/retry` | 重试运行 |
| GET | `/api/projects/{project_id}/matrix` | 响应矩阵 |
| POST | `/api/findings/{finding_id}/review` | 人工复核；请求含 `action`（确认/排除/待核/改判）与理由，记录历史 |
| GET | `/api/runs/{run_id}/report?format=` | 导出报告；`format` 支持 `docx`、`xlsx`、`json`、`pdf`；要求运行状态为 `succeeded` |

约定：

- 运行状态：`queued`、`running`、`succeeded`、`failed`；启动失败会写明 `error` 与 `mode_reason`。
- 运行模式：`rule` 或 `rule+model`；`summary.switches` 保存本次规则、模型、知识、联网策略的实际取值。
- 项目对象的分析开关字段：`rule_analysis_enabled`、`model_judgement_enabled`、`knowledge_recall_enabled`，以及项目联网策略；只影响后续运行，不改变历史结论。
- 导出的 Word/Excel/PDF 与 JSON 共用稳定 Finding ID 和同一套展示编号；证据含文件、页码、坐标与原文摘录；关系表区分企业登记关联与文件/行为证据。
- 导出响应必须校验 HTTP 状态、Content-Type 与非空内容；失败时不生成空文件。

### 3.4 招标要求清单与冲突

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/projects/{project_id}/requirements` | 要求清单，按阶段与类型过滤 |
| POST | `/api/projects/{project_id}/requirements/extract` | 从招标文件抽取要求 |
| PATCH | `/api/requirements/{requirement_id}` | 人工编辑要求条款 |
| GET | `/api/projects/{project_id}/requirement-conflicts` | 冲突列表 |
| POST | `/api/requirements/{requirement_id}/resolve` | 处理冲突并填写说明 |

### 3.5 规则库

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/rules` | 规则列表：55 条登记、分类、依据、强度、启停与命中统计 |
| PUT | `/api/rules/{code}` | 调整启停或强度（需 `rule.maintain`），变更留痕并在下一次分析生效 |

规则口径：55 条 = 标前 35 + 标中 20；54 条自动执行，B7-01 为 `manual_only`（仅人工核验）；B3-07、B3-08 为统计提示，不参与定级。

### 3.6 知识库

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/knowledge/collections` | 集合元数据（九个集合、层级、状态与统计） |
| GET | `/api/knowledge/items` | 条目分页；支持 `collection`、`layer`、`project_id`、`status`、`q` 过滤 |
| GET/POST/PUT/DELETE | `/api/knowledge/items[/{item_id}]` | 条目读取、新建、编辑、删除；写操作需 `rule.maintain` |
| POST | `/api/knowledge/items/{item_id}/submit` | 提交审核 |
| POST | `/api/knowledge/items/{item_id}/review` | 审核决定（通过/退回） |
| POST | `/api/knowledge/items/{item_id}/publish` | 发布（公用知识范围需双人复核） |
| POST | `/api/knowledge/items/{item_id}/deprecate` | 废止或标记被替代 |
| GET | `/api/knowledge/items/{item_id}/file` | 条目的原件下载 |
| GET | `/api/knowledge/review-queue` | 待审队列 |
| POST | `/api/knowledge/search` | 知识检索；按集合、层级、项目、状态过滤，返回命中条款与来源 |
| GET/POST | `/api/knowledge/promotions` | 沉淀候选列表 / 从复核记录提交候选 |
| POST | `/api/knowledge/promotions/{promotion_id}/review` | 审批沉淀候选 |
| GET/PUT | `/api/knowledge/rules`、`/api/knowledge/rules/{rule_id}` | 规则条目读取与维护（与 `/api/rules` 共享数据） |
| POST | `/api/knowledge/rules/import` | 导入规则包 |
| GET/POST | `/api/projects/{project_id}/knowledge`、`.../knowledge/ingest` | 项目知识列表 / 补齐材料沉淀 |
| GET | `/api/knowledge/documents` | 项目文档类知识聚合视图 |
| 兼容 | `/api/kb/*` | 旧知识库接口保留兼容，新功能使用 `/api/knowledge/*` |

知识约定：

- 集合九类：项目文档、企业资料、内部制度、法规、规则、标准、范例、案例、术语；层级三层：公用、领域、项目。
- 状态：草稿、待审、已发布、已废止、被替代；检索只返回已发布条目。
- 严格依据召回由 `knowledge/basis.py` 解析法规名与条、项，`knowledge/recall.py` 的 `exact_basis=True` 只返回指定条款，无命中返回空数组。

### 3.7 外部数据与公开检索

| 方法 | 路径 | 说明 |
|---|---|---|
| GET/PUT | `/api/verifiers`、`/api/verifiers/{verifier_id}` | 核验源配置与启停 |
| POST | `/api/verifiers/{verifier_id}/dry-run` | 核验源演练 |
| GET/POST | `/api/verifiers/{verifier_id}/snapshots` | 快照列表 / 导入快照 |
| POST | `/api/verifications` | 发起核验任务；`GET /api/jobs/{job_id}` 查询进度与结果 |
| GET | `/api/projects/{project_id}/external/facts` | 项目已核验外部事实（始终排除 `facts.demo=true`） |
| GET/POST | `/api/credentials`、`DELETE /api/credentials/{credential_id}` | 检索源凭据管理；密钥加密保存，接口只回掩码 |
| GET/POST/PUT/DELETE | `/api/refresh-plans[/{plan_id}]` | 刷新计划；`POST .../run` 手动执行，`GET /api/refresh-runs` 查看记录 |
| GET/PUT | `/api/network/policy`、`/api/projects/{project_id}/network-policy` | 全局联网策略 / 项目级联网策略 |
| GET | `/api/web-search/status` | 检索源状态、不可用原因与接入说明 |
| POST | `/api/web-search` | 按关键词检索公开网页，只返回未核实候选 |
| POST | `/api/projects/{project_id}/web-lookup` | 按项目投标人发起公开网页检索；结果只作候选，未经确认不写 `ExternalFact` |
| GET/POST | `/api/assistance-requests` 及相关动作 | 资料补全请求：提供、解决、忽略 |
| GET/DELETE | `/api/providers`、`/api/providers/{name}` 及相关路由 | 兼容的外部核验源接口 |

外部事实约定：所有业务读取入口排除模拟事实；公开网页候选带未核实状态，进入人工确认流程前不得用于实体图、评级或报告结论。

### 3.8 通知

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/notifications` | 当前用户通知列表 |
| POST | `/api/notifications/read` | 标记已读 |
| GET | `/api/notifications/channels` | 通知渠道配置 |
| PUT | `/api/notifications/channels/{channel_id}` | 修改渠道 |
| POST | `/api/notifications/test` | 发送测试通知 |

### 3.9 智能体、模型服务、实体关系与分析策略

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/assistant/chat` | 整段问答 |
| POST | `/api/assistant/chat/stream` | SSE 流式问答，事件包括文本增量、工具调用与结束 |
| GET/DELETE | `/api/assistant/conversations[/{conversation_id}]` | 会话列表、历史会话、删除 |
| GET/PUT | `/api/assistant/skills[/{key}]` | 技能列表 / 启停配置（需 `user.manage`） |
| GET/POST/DELETE | `/api/assistant/mcp` 及相关探测 | MCP 服务配置与探测 |
| GET | `/api/assistant/judgements` | 模型研判记录分页 |
| GET | `/api/models` | 模型提供方与当前模型状态（密钥掩码） |
| POST/PUT/DELETE | `/api/models/providers`、`/api/models/profiles` 相关路由 | 模型提供方与多组配置管理（需 `user.manage`） |
| POST | `/api/models/probe` | 探测模型能力与连通性 |
| GET/POST | `/api/projects/{project_id}/entities/graph`、`.../entities/clues`、`.../entities/rebuild` | 实体关系图、线索与重建 |
| GET/PUT | `/api/analysis/policy` | 分析策略（低置信度才送模型、法定必送、单次模型上限、温度等） |

### 3.10 系统、运维与基础数据

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/system/status` | 数据库、模型、检索源、后台任务等运行状态 |
| POST | `/api/system/backup` | 触发备份（需 `user.manage`） |
| GET | `/api/system/logs` | 查看系统日志（需 `user.manage`） |
| GET/POST | `/api/samples/load` | 内置数据载入（仅本地模式/未初始化场景可用，生产关闭 fixtures） |
| GET | `/api/features` | 前端能力开关（如是否展示内置项目），只返回布尔值 |

### 3.11 总览与聚合

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/overview` | 总览：指标、风险等级分布、标前/标中特征命中、优先处理项目、运行中分析、待办与最近运行 |
| GET | `/api/runs/{run_id}/trace` | 全链路六环追踪与步骤明细 |
| GET | `/api/web-search/status` | 检索源真实状态与接入提示 |
| GET | `/api/rules` | 规则命中与启停状态 |

## 4. 数据表

### 4.1 项目与材料

| 表 | 主要字段 |
|---|---|
| `projects` | `id`、`name`、`procurement_mode`、`jurisdiction`、`industry`、`group_name`、`stage`、`owner_id`、`reviewer_id`、`rule_analysis_enabled`、`model_judgement_enabled`、`knowledge_recall_enabled`、`archived_at`、`created_at` |
| `bidders` | `id`、`project_id`、`name`、`credit_code`、`package_no`、`note` |
| `documents` | `id`、`project_id`、`bidder_id`、`role`（`tender`/`bid`/`platform`/`evaluation`）、`title`、`file_name`、`storage_path`、`sha256`、`mime`、`size`、`page_count`、`version`、`parse_status` |
| `requirements` | `id`、`project_id`、`document_id`、`kind`、`marker`、`text`、`consequence`、`page_no`、`bbox`、`priority`、`source`、`edited` |
| `requirement_conflicts` | `id`、`project_id`、`kind`、`requirement_ids`、`detail`、`status`、`note`、`resolved_by`、`resolved_at` |

### 4.2 运行、线索与复核

| 表 | 主要字段 |
|---|---|
| `runs` | `id`、`project_id`、`stage`（`pre`/`mid`）、`status`、`mode`（`rule`/`rule+model`）、`mode_reason`、`summary`（JSON，含 `switches`、`finding_ids` 等）、`error`、`started_at`、`finished_at` |
| `run_steps` | `id`、`run_id`、`seq`、`key`、`name`、`status`、`detail`（JSON 摘要）、`started_at`、`finished_at` |
| `findings` | `id`、`run_id`、`project_id`、`stage`、`rule_id`、`category`、`title`、`grade`、`fact`、`reason`、`other_explanations`、`suggestion`、`basis`、`evidence`、`document_id`、`bidder_id`、`rule_strength`、`model_grade`、`model_confidence`、`model_reason`、`citation_passed`、`citation_note`、`fusion_decision`、`channel`、`excluded_reason`、`review_status` |
| `finding_reviews` | `id`、`finding_id`、`action`、`old_grade`、`new_grade`、`note`、`reviewer`、`created_at` |
| `analysis_policy` | 低置信度送模型、法定必送、单次上限、温度、更新人 |

### 4.3 知识库

| 表 | 主要字段 |
|---|---|
| `knowledge_items` | `id`、`collection`、`layer`、`domain`、`project_id`、`title`、`source`、`source_url`、`legal_level`、`effective_from`、`effective_to`、`wording`、`credibility`、`status`、`current_version_id`、`published_version_id`、`replaced_by`、`strength`、`enabled`、`hit_count`、`project_kind`、`origin`、`needs_recheck` |
| `knowledge_versions` | `id`、`item_id`、`version_no`、`content`、`file_id`、`embedding_status`、`state`、`scope` |
| `knowledge_reviews` | `id`、`item_id`、`version_id`、`decision`、`note`、`reviewer`、`at` |
| `knowledge_promotions` | `id`、`source_type`、`source_id`、`project_id`、`proposed_layer`、`proposed_collection`、`content`、`status`、`item_id` |

### 4.4 外部数据、通知与权限

| 表 | 主要字段 |
|---|---|
| `verifier_configs`、`credentials` | 核验源配置、加密凭据与掩码、过期与撤销状态 |
| `verification_jobs`、`external_facts` | 核验任务与外部事实；`facts` 中可能包含 `demo` 标记，业务读取必须排除 `demo=true` |
| `assistance_requests`、`refresh_plans`、`refresh_runs` | 资料补全请求、刷新计划与执行记录 |
| `notification_channels`、`notifications`、`network_policies` | 通知渠道、站内通知、全局/项目联网策略 |
| 认证与审计表 | 用户、角色、会话、登录失败、审计、审批；密码与令牌只存哈希或加密值 |

### 4.5 智能体与模型配置

| 表 | 用途 |
|---|---|
| `assistant_conversations`、`assistant_messages` | 会话与消息，按用户、项目隔离，保存工具调用摘要 |
| `assistant_skills`、`mcp_servers` | 技能启停与 MCP 服务配置（敏感请求头加密） |
| 模型提供方与配置表 | 多组模型地址、模型名与密钥引用；密钥不随接口明文返回 |

## 5. 迁移与初始化

- 版本化迁移位于 `backend/migrations/`，文件名为 `NNN_描述.sql`，当前到 `050_project_analysis_switches.sql`。
- 启动时先由 SQLAlchemy 建表，再执行未应用的迁移；迁移必须幂等，兼容新库与已有库。
- `050` 为项目新增分析开关列并回填默认值；服务端与 API 同步校验“规则关 + 模型开”非法组合。
- 内置法规、规则种子在启动后幂等装载，不覆盖用户修改；知识库的表达式索引与向量列由服务自检补齐。
- 上次进程异常退出遗留的 `running` 运行在启动时标记为失败并记录原因，不伪造成功结果。

## 6. 前端约定

- 类型定义在 `frontend/src/lib/types/`，与后端 Pydantic 模型及数据库列保持一致；接口字段变化必须同步类型、适配与测试。
- API 客户端统一处理 Cookie、同源、错误体与取消信号；导出类请求必须检查 HTTP 状态、Content-Type 与非空 Blob。
- 报告页使用稳定 Finding ID 作为锚点（`report-finding-{id}`）；旧数据仅在 `rule_id + 完整标题` 唯一匹配时回退，重复标题不猜测。
- 数据适配层 `frontend/src/lib/data/live.ts` 合并报告 JSON 与完整分析数据，并保持关联组归并稳定；不要拆散同一主体集合的关联组。
- 状态管理以 TanStack Query 缓存为主；历史运行快照展示为只读视图，不复用当前运行的写操作入口。
- 文本、按钮、空态与错误提示使用统一中文用语表；颜色令牌与组件样式以 `tokens.css` 与 `DESIGN.md` 为准。

## 7. 接入点

- 新分析阶段或规则类型：在 `inspection/` 增加规则加载与执行，复用 `common.Draft` 生成 `finding_id`，经 `engine` 写入统一运行追踪；在 `api/rules.py` 与知识规则条目保持同步。
- 新知识集合或审核动作：沿用 `knowledge/constants.py` 的集合/层级/状态枚举，保持严格依据召回接口不变；导入入口必须校验来源与状态。
- 新外部事实来源：在 `external/` 实现验证器并写入 `ExternalFact`，查询入口统一使用排除 `demo=true` 的查询辅助函数；公开网页来源只能产生候选。
- 新模型能力：通过 `llm/client.py` 与 `assistant_*` 接入，保留工具调用与模型调用摘要追踪，不记录密钥、完整提示词与敏感原文。
- 新前端页面或组件：复用现有 API 客户端、类型与设计令牌；涉及写操作时同步路由权限表与前端权限判断，并补充单元测试。