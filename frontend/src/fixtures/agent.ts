/**
 * 智能体工作台夹具：模型意见记录、分析能力三层、按任务配置的模型、能查与不能改的边界、外部智能体。
 * 融合约定：规则等级、模型意见、最终等级并排显示；模型的标签与理由不一致时不采用标签，转人工确认；
 * 强规则命中时模型反对只降一级。界面上只出现配置的模型名称，不出现内部编号。
 */
import type { AgentWorkbench, CapabilityLayer, ExternalAgent, JudgementRecord, JudgementStats, ModelProfile } from '@/lib/types/agent'
import { tz } from './catalog'

/* ---------------------------------- 项目目录 ---------------------------------- */

const PROJECTS = {
  a41c: { id: 'a41c0f7e9b21', name: '2026年度园区路灯及景观照明养护工程' },
  b7e2: { id: 'b7e2d4a09c15', name: '员工办公笔记本电脑及台式机采购项目' },
  f28c: { id: 'f28c6d4b0e71', name: '数据园区安保服务采购项目' },
  d40b: { id: 'd40b8e2fa6c15', name: '培训中心教学楼修缮工程' },
  e5f7: { id: 'e5f7a1b9d038', name: '滨江景观照明设施运行维护服务项目' },
}

/* ---------------------------------- 模型意见记录 ---------------------------------- */

const record = (
  id: string,
  at: string,
  project: { id: string; name: string },
  rest: Omit<JudgementRecord, 'id' | 'at' | 'project_id' | 'project_name'>,
): JudgementRecord => ({ id, at, project_id: project.id, project_name: project.name, ...rest })

export const RECORDS: JudgementRecord[] = [
  /* ---------- 模型支持：采用规则默认等级 ---------- */
  record('jr-01', tz('2026-12-01T09:40:00'), PROJECTS.a41c, {
    clue_title: '两家投标文件由同一台电脑、同一把加密锁制作',
    category: 'B1',
    rule_grade: '重点核查',
    model_opinion: '支持',
    final_grade: '重点核查',
    reason: '开标记录显示两家的制作机器码与加密锁号完全一致，上传时间只相隔 4 分钟；不是软件默认值，也不见于代办机构说明，属于法定视为串通的情形。',
    consistent: true,
  }),
  record('jr-02', tz('2026-12-01T09:52:00'), PROJECTS.a41c, {
    clue_title: '两份技术标的养护方案有 9 段文字完全相同',
    category: 'B3',
    rule_grade: '重点核查',
    model_opinion: '支持',
    final_grade: '重点核查',
    reason: '相同段落出现在自主编制的养护方案章节，不是招标文件原文，也不是行业通用表述，且与同一把加密锁制作相互印证。',
    consistent: true,
  }),
  record('jr-03', tz('2026-12-01T10:05:00'), PROJECTS.a41c, {
    clue_title: '两家投标保证金从同一账户转出',
    category: 'B10',
    rule_grade: '重点核查',
    model_opinion: '支持',
    final_grade: '重点核查',
    reason: '开标记录显示两家的保证金转出账户为同一个对公账户，与各自的基本户都不符，未见合理解释。',
    consistent: true,
  }),
  record('jr-04', tz('2026-12-02T14:10:00'), PROJECTS.b7e2, {
    clue_title: '两家报价之差恰好是一批显示器的供货价差',
    category: 'B3',
    rule_grade: '疑似异常',
    model_opinion: '支持',
    final_grade: '疑似异常',
    reason: '两家开标一览表总价相差 21.6 万元，与同一型号显示器 600 台的常见供货价差一致，差异规律成立。',
    consistent: true,
  }),
  record('jr-05', tz('2026-12-02T14:22:00'), PROJECTS.b7e2, {
    clue_title: '两家的投标文件在同一晚十分钟内先后保存',
    category: 'B1',
    rule_grade: '重点核查',
    model_opinion: '支持',
    final_grade: '重点核查',
    reason: '两份文件的创建时间相差 6 分钟，都在投标截止前一晚的同一时段，作者不是软件默认用户名，也没有共用工位的说明。',
    consistent: true,
  }),
  record('jr-06', tz('2026-12-03T09:15:00'), PROJECTS.f28c, {
    clue_title: '两家项目人员名单里的领班与队长是同两个人',
    category: 'B2',
    rule_grade: '重点核查',
    model_opinion: '支持',
    final_grade: '重点核查',
    reason: '两家投标文件的项目人员表里，保洁领班与安保队长的姓名、身份证号完全一致，同名巧合可以排除。',
    consistent: true,
  }),
  record('jr-07', tz('2026-12-03T09:27:00'), PROJECTS.f28c, {
    clue_title: '两家的保洁作业流程有 7 段雷同',
    category: 'B3',
    rule_grade: '重点核查',
    model_opinion: '支持',
    final_grade: '重点核查',
    reason: '雷同段落都在自主编制的作业流程章节，剔除招标文件原文后相似度仍达到 0.92，超出行业通用写法的范围。',
    consistent: true,
  }),
  record('jr-08', tz('2026-12-04T09:35:00'), PROJECTS.d40b, {
    clue_title: '同一本建造师注册证书出现在两家的投标文件里',
    category: 'B2',
    rule_grade: '重点核查',
    model_opinion: '支持',
    final_grade: '重点核查',
    reason: '两家附上的建造师注册证书注册编号相同，一个建造师只能注册在一家单位，注册归属需要主管部门进一步确认。',
    consistent: true,
  }),
  record('jr-09', tz('2026-12-05T10:30:00'), PROJECTS.e5f7, {
    clue_title: '一家的高管持有另一家 40% 股权',
    category: 'B6',
    rule_grade: '疑似异常',
    model_opinion: '支持',
    final_grade: '疑似异常',
    reason: '企业登记快照显示两家存在高管交叉持股，关系来源与登记时间都已在检索平台注明。',
    consistent: true,
  }),

  /* ---------- 模型推翻：强规则只降一级，弱信号不报 ---------- */
  record('jr-10', tz('2026-12-01T11:30:00'), PROJECTS.a41c, {
    clue_title: '两份投标文件的文档作者是同一个账号',
    category: 'B1',
    rule_grade: '重点核查',
    model_opinion: '推翻',
    final_grade: '疑似异常',
    reason: '作者 administrator 是办公软件的默认用户名，在规则包默认名单里，不指向任何实际编制人；强规则命中只能降一级，转入人工抽样。',
    consistent: true,
  }),
  record('jr-11', tz('2026-12-02T15:03:00'), PROJECTS.b7e2, {
    clue_title: '两家的技术参数响应表有 12 段与招标文件原文逐字相同',
    category: 'B3',
    rule_grade: '重点核查',
    model_opinion: '推翻',
    final_grade: '疑似异常',
    reason: '响应表本就是照录招标文件技术要求的格式，逐字相同不构成异常一致；强规则命中只能降一级，保留待人工抽样。',
    consistent: true,
  }),
  record('jr-12', tz('2026-12-05T10:41:00'), PROJECTS.e5f7, {
    clue_title: '两家投标文件里的灯具实景图片相同',
    category: 'B3',
    rule_grade: '疑似异常',
    model_opinion: '推翻',
    final_grade: '未发现异常',
    reason: '图片来自厂商公开图册的产品渲染图，两家都可以直接取用，不指向共同编制；弱信号不报，记入排除日志。',
    consistent: true,
  }),

  /* ---------- 模型存疑：规则等级先保留，标待人工确认 ---------- */
  record('jr-13', tz('2026-12-04T09:48:00'), PROJECTS.d40b, {
    clue_title: '两家拟把防水工程分包给同一家分包商',
    category: 'B6',
    rule_grade: '疑似异常',
    model_opinion: '存疑',
    final_grade: '疑似异常',
    reason: '分包商名称一致，但两家提供的分包协议版本不同、金额不同，无法确认是否同一份协议，需要调取分包商的确认函。',
    consistent: true,
  }),
  record('jr-14', tz('2026-12-03T11:00:00'), PROJECTS.f28c, {
    clue_title: '两家投标文件的上传 IP 相同',
    category: 'B1',
    rule_grade: '一般关注',
    model_opinion: '存疑',
    final_grade: '一般关注',
    reason: '两家的注册地址在同一园区，可能共用办公网络的出口地址；需要交易平台补充各家的宽带办理记录再确认。',
    consistent: true,
  }),
  record('jr-15', tz('2026-12-02T10:18:00'), PROJECTS.a41c, {
    clue_title: '三家报价呈等差排列',
    category: 'B3',
    rule_grade: '疑似异常',
    model_opinion: '存疑',
    final_grade: '疑似异常',
    reason: '三家报价等差 26.8 万元，差值恰为一台高空作业车的年租金，不能排除各自独立测算的巧合，要看报价明细的构成。',
    consistent: true,
  }),
  record('jr-16', tz('2026-12-02T16:40:00'), PROJECTS.b7e2, {
    clue_title: '两家授权书上的制造商联系电话相同',
    category: 'B2',
    rule_grade: '重点核查',
    model_opinion: '存疑',
    final_grade: '重点核查',
    reason: '相同号码是制造商总机，代理商共用总机的做法常见；需要制造商出具说明后再定。',
    consistent: true,
  }),
  record('jr-17', tz('2026-12-04T10:22:00'), PROJECTS.d40b, {
    clue_title: '两家的安全文明施工措施费单价一致',
    category: 'B3',
    rule_grade: '一般关注',
    model_opinion: '存疑',
    final_grade: '一般关注',
    reason: '单价与当期信息价的常用取值一致，也可能是参照同一份定额测算，需要看两家的取费依据原文。',
    consistent: true,
  }),

  /* ---------- 标签与理由不一致：不采用标签，转人工确认 ---------- */
  record('jr-18', tz('2026-12-06T15:20:00'), PROJECTS.e5f7, {
    clue_title: '两家的灯具维护保养计划有 6 段完全相同',
    category: 'B3',
    rule_grade: '疑似异常',
    model_opinion: '支持',
    final_grade: '疑似异常',
    reason: '相同段落属于厂商公开的产品介绍与行业通用写法，非必然串标。结论标签与理由不一致，不采用标签，转人工确认。',
    consistent: false,
  }),
  record('jr-19', tz('2026-12-03T14:05:00'), PROJECTS.f28c, {
    clue_title: '两家投标保证金从同一账户转出',
    category: 'B10',
    rule_grade: '重点核查',
    model_opinion: '推翻',
    final_grade: '重点核查',
    reason: '开标记录显示两家的保证金转出账户号码完全一致，转出时间都在开标前一天上午，未见合理解释。结论标签与理由不一致，不采用标签，转人工确认。',
    consistent: false,
  }),
]

export const STATS: JudgementStats = {
  total: RECORDS.length,
  supported: RECORDS.filter((item) => item.consistent && item.model_opinion === '支持').length,
  overruled: RECORDS.filter((item) => item.consistent && item.model_opinion === '推翻').length,
  doubtful: RECORDS.filter((item) => item.consistent && item.model_opinion === '存疑').length,
  manual: RECORDS.filter((item) => !item.consistent).length,
}

/* ---------------------------------- 分析能力三层 ---------------------------------- */

export const LAYERS: CapabilityLayer[] = [
  {
    key: 'offline',
    name: '离线规则与知识库',
    description: '按规则库逐条比对材料，知识库为每条线索提供手法解释与法规依据。',
    status: 'available',
    detail: '九类特征与体检规则全部可用，分析不依赖外网；缺哪类材料时对应类别标为未分析，不静默略过。',
  },
  {
    key: 'model',
    name: '模型',
    description: '对规则命中的线索逐条给出支持、推翻或存疑的意见与理由，再综合关联组结论。',
    status: 'available',
    detail: '已配置的三个模型里两个已连通，逐条意见与关联组结论正常出结果；模型意见只进融合，不直接定级。',
  },
  {
    key: 'retrieval',
    name: '检索平台',
    description: '对外取得企业登记、信用、资质与历史中标等信息，补齐主体关联与历史行为的证据。',
    status: 'partial',
    detail: '本单位历史中标、投标人准入库与已导入的企业登记快照可用；执行信息与外部历史中标只能人工查询登记，涉及股东关联与陪标的线索要等人工登记结果才能补全。',
  },
]

/* ---------------------------------- 模型配置 ---------------------------------- */

export const MODELS: ModelProfile[] = [
  {
    id: 'model-clue',
    task: '线索逐条意见',
    model_name: '通用大模型·标准版',
    enabled: true,
    status: 'connected',
    latency_ms: 1840,
    checked_at: tz('2026-12-07T08:30:00'),
  },
  {
    id: 'model-group',
    task: '关联组综合结论',
    model_name: '长文本模型',
    enabled: true,
    status: 'connected',
    latency_ms: 2460,
    checked_at: tz('2026-12-07T08:30:00'),
  },
  {
    id: 'model-tender',
    task: '招标文件体检',
    model_name: '轻量模型·快速版',
    enabled: true,
    status: 'unverified',
    latency_ms: null,
    checked_at: null,
  },
]

/* ---------------------------------- 能查与不能改 ---------------------------------- */

export const BOUNDARY = {
  can: [
    '读取项目的材料、线索、关联组与分析结果，并在回答里引用',
    '从一条线索直接跳到对应的原文位置与证据编号',
    '在知识库里检索围标串标手法、典型情形与法规依据',
    '回答“这一组凭什么这么定级”，把事实与推断分开讲',
  ],
  cannot: [
    '不修改分析结果、线索等级与关联组结论',
    '不启用停用规则，也不调整任何阈值',
    '不替人做围标串标认定，结论只作为复核参考',
    '不把检索平台没有查到的内容写成已核实的事实',
  ],
}

/* ---------------------------------- 外部智能体 ---------------------------------- */

export const EXTERNAL_AGENTS: ExternalAgent[] = [
  {
    id: 'agent-compliance',
    name: '采购文件合规助手',
    description: '上级单位的采购合规智能体，负责招标文件的合规问题提示，对接后可在智能体页直接查看它的体检结论。',
    connected: true,
  },
  {
    id: 'agent-contract',
    name: '合同风险扫描助手',
    description: '兄弟单位的合同文本风险智能体，计划对接后补充履约阶段的风险信号，尚未完成对接。',
    connected: false,
  },
]

export const AGENT_WORKBENCH: AgentWorkbench = {
  stats: STATS,
  records: RECORDS,
  layers: LAYERS,
  models: MODELS,
  boundary: BOUNDARY,
  external_agents: EXTERNAL_AGENTS,
}
