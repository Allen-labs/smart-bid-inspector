/**
 * 项目六：数据园区安保服务。主体关联的情形：泮塘保安的监事殷既明同时持有橦桦物业 40% 的股权。
 * 但本项目里两家的制作机器、保证金账户与文档属性都不相同，没有看到投标行为协同，定为一般关注，待复核。
 */
import { tz } from './catalog'
import { EvidenceBuilder, clue, group, link, material, mb, type DocRef, type PlatformTable } from './helpers'
import type { RelationGraph } from '@/lib/types/analysis'
import type { ProjectFixture } from './types'
import { TENDER_CHECKS } from './tenderChecks'

const doc = (id: string, file_name: string, bidder?: { id: string; name: string }): DocRef => ({
  id,
  file_name,
  bidder_id: bidder?.id ?? null,
  bidder_name: bidder?.name ?? null,
})

const a = { id: 'bd-6d4b-a1', name: '上海泮塘保安服务有限公司' }
const b = { id: 'bd-6d4b-a2', name: '上海橦桦物业管理有限公司' }
const c = { id: 'bd-6d4b-a3', name: '上海俨宁保安服务有限公司' }
const d = { id: 'bd-6d4b-a4', name: '上海恪言安保科技有限公司' }

const TENDER = doc('dc-6d4b-01', '数据园区安保服务采购项目招标文件.pdf')
const A_BID = doc('dc-6d4b-02', '上海泮塘保安服务有限公司-投标文件.pdf', a)
const B_BID = doc('dc-6d4b-03', '上海橦桦物业管理有限公司-投标文件.pdf', b)
const C_BID = doc('dc-6d4b-04', '上海俨宁保安服务有限公司-投标文件.pdf', c)
const D_BID = doc('dc-6d4b-05', '上海恪言安保科技有限公司-投标文件.pdf', d)
const PLATFORM = doc('dc-6d4b-06', '开标记录导出表.xlsx')
const REGISTRY = doc('dc-6d4b-07', '企业登记信息导出表.xlsx')

const platform = {
  columns: ['序号', '投标人', '投标报价（元）', '保证金转出账户', '制作机器码', '加密锁号', '上传地址', '上传时间'],
  rows: [
    ['1', a.name, '1,864,200.00', '建设银行上海金桥支行 3102 2088 6641 037', '3D7A-61C8-B0F4-92E5', 'SH20261104221308', '116.236.170.42', '2026-11-26 09:08:23'],
    ['2', b.name, '1,829,600.00', '工商银行上海张扬支行 1001 5543 7209 882', '8E21-C3B9-47D0-56AF', 'SH20261099135477', '101.87.204.16', '2026-11-26 09:15:56'],
    ['3', c.name, '1,902,300.00', '交通银行上海浦东支行 6222 6031 4417 905', 'B45F-08D2-9E63-1C70', 'SH20261112896034', '140.205.61.89', '2026-11-26 09:27:44'],
    ['4', d.name, '1,847,500.00', '招商银行上海张江支行 7531 0926 5584 213', 'F09C-72E4-3A18-D6B5', 'SH20261087541209', '210.177.45.203', '2026-11-26 09:36:12'],
  ],
}

/** 检索平台登记的企业登记信息 */
const registryTable: PlatformTable = {
  columns: ['企业名称', '姓名', '职务或持股比例'],
  rows: [
    ['上海泮塘保安服务有限公司', '宦岳龄', '法定代表人，执行董事，持股 100%'],
    ['上海泮塘保安服务有限公司', '殷既明', '监事'],
    ['上海橦桦物业管理有限公司', '阚树声', '法定代表人，执行董事，持股 60%'],
    ['上海橦桦物业管理有限公司', '殷既明', '股东，持股 40%'],
  ],
}

const ev = new EvidenceBuilder()

/* ---------------- 关联组：泮塘保安 与 橦桦物业 ---------------- */

const c1 = clue({
  rule_id: 'B6-01',
  category: 'B6',
  title: '泮塘的监事持有橦桦物业 40% 的股权',
  evidence: [
    ev.platform(REGISTRY, registryTable, '企业登记信息第 2 行', '殷既明任上海泮塘保安服务有限公司监事，备案日期 2024-06-17', [[1, 1], [1, 2]]),
    ev.platform(REGISTRY, registryTable, '企业登记信息第 4 行', '殷既明持有上海橦桦物业管理有限公司 40% 股权，变更登记日期 2026-09-18', [[3, 1], [3, 2]]),
  ],
  fact: '检索平台登记的企业登记信息显示：殷既明自 2024 年 6 月起任泮塘保安的监事，同时持有橦桦物业 40% 的股权（2026 年 9 月 18 日变更登记）。两家是本项目里仅有的存在人员与股权交叉的投标人。',
  inference: '监事与股东身份交叉，说明两家存在关联关系。但关联不必然导致本次投标串通：也可能是正常的个人对外投资。结合本项目看，两家的制作机器、保证金账户与文档属性都不相同，报价也没有规律性关系，暂未看到投标行为协同的迹象。',
  next_step: '核对两家近两年在本市其他采购项目里是否同时投标、中标是否呈轮流坐庄；同时向登记机关核对殷既明任职与持股变更的完整时间线，确认关联关系的起始时间。',
  rule_grade: '疑似异常',
  grade: '一般关注',
  model: { opinion: '存疑', reason: '高管交叉持股说明两家有关联，但不必然导致围标，要看两家在本项目里的投标行为是否协同；本项目里两家的文档属性、制作机器与保证金账户都不相同，定为一般关注。' },
})

const g1 = group({
  id: 'g-6d4b-1',
  bidder_ids: [a.id, b.id],
  bidder_names: [a.name, b.name],
  grade: '一般关注',
  statutory: false,
  clues: [c1],
  hardest_text: '一家的高管持有另一家 40% 股权',
  conclusion:
    '泮塘保安与橦桦物业存在人员与股权上的关联：泮塘的监事殷既明持有橦桦 40% 的股权。但本次投标里两家的制作机器、保证金账户与文档属性都不相同，报价没有规律性关系，没有看到投标行为协同，定为一般关注。',
})

/* ---------------- 关系图谱 ---------------- */

const N_PERSON = 'n-person'

const graph: RelationGraph = {
  nodes: [
    { id: a.id, kind: 'bidder', label: a.name, bidder_id: a.id, grade: '一般关注', sub: '报价 186.42 万元' },
    { id: b.id, kind: 'bidder', label: b.name, bidder_id: b.id, grade: '一般关注', sub: '报价 182.96 万元' },
    { id: c.id, kind: 'bidder', label: c.name, bidder_id: c.id, grade: null, sub: '报价 190.23 万元' },
    { id: d.id, kind: 'bidder', label: d.name, bidder_id: d.id, grade: null, sub: '报价 184.75 万元' },
    { id: N_PERSON, kind: 'person', label: '殷既明', sub: '泮塘的监事、橦桦持股 40% 的股东' },
  ],
  edges: [
    link(a.id, b.id, 'B6', [c1]),
    link(a.id, N_PERSON, 'B6', [c1]),
    link(b.id, N_PERSON, 'B6', [c1]),
  ],
}

const startedAt = [tz('2026-12-04T14:52:07')]

export const p6: ProjectFixture = {
  bidders: [a, b, c, d],
  card: {
    id: 'f28c6d4b0e71',
    name: '数据园区安保服务采购项目',
    industry: 'property_service',
    procurement_mode: '公开招标',
    group: '采购一组',
    owner: '竺文岚',
    bidder_count: 4,
    document_count: 7,
    status: 'reviewing',
    grade: '一般关注',
    group_count: 1,
    clue_count: 1,
    hardest_evidence: '一家的高管持有另一家 40% 股权',
    analysis_count: 1,
    last_analysis_at: startedAt[0]!,
    created_at: tz('2026-11-10T14:12:36'),
    pack: 'property_service',
    reviewed_group_count: 0,
    can_review: true,
  },
  documents: [TENDER, A_BID, B_BID, C_BID, D_BID, PLATFORM, REGISTRY],
  materials: [
    material({ id: TENDER.id, role: 'tender', title: '招标文件', file_name: TENDER.file_name, bidder_id: null, bidder_name: null, page_count: 64, size: mb(2.8) }, tz('2026-11-11T10:26:13')),
    material({ id: A_BID.id, role: 'bid', title: '投标文件', file_name: A_BID.file_name, bidder_id: a.id, bidder_name: a.name, page_count: 88, size: mb(10.9) }, tz('2026-11-26T14:04:38')),
    material({ id: B_BID.id, role: 'bid', title: '投标文件', file_name: B_BID.file_name, bidder_id: b.id, bidder_name: b.name, page_count: 96, size: mb(12.4) }, tz('2026-11-26T14:07:52')),
    material({ id: C_BID.id, role: 'bid', title: '投标文件', file_name: C_BID.file_name, bidder_id: c.id, bidder_name: c.name, page_count: 84, size: mb(9.8) }, tz('2026-11-26T14:11:16')),
    material({ id: D_BID.id, role: 'bid', title: '投标文件', file_name: D_BID.file_name, bidder_id: d.id, bidder_name: d.name, page_count: 92, size: mb(11.6) }, tz('2026-11-26T14:14:29')),
    material({ id: PLATFORM.id, role: 'platform', title: '开标记录导出表', file_name: PLATFORM.file_name, bidder_id: null, bidder_name: null, page_count: 1, size: 15_980 }, tz('2026-11-26T15:21:37')),
    material({ id: REGISTRY.id, role: 'platform', title: '企业登记信息（检索平台登记）', file_name: REGISTRY.file_name, bidder_id: null, bidder_name: null, page_count: 2, size: 9_460 }, tz('2026-11-28T10:12:05')),
  ],
  platform,
  missingKeys: ['evaluation', 'history'],
  analysis: {
    started_at: startedAt[0]!,
    finished_at: tz('2026-12-04T14:53:51'),
    grade: '一般关注',
    conclusion:
      '一般关注。泮塘保安的监事殷既明同时持有橦桦物业 40% 的股权，两家存在关联关系；但本项目里两家的制作机器、保证金账户与文档属性都不相同，报价没有规律性关系，没有看到投标行为协同。建议核实两家在其他项目里的投标情况后再定。',
    groups: [g1],
    graph,
    timeline: [
      { id: 't1', kind: 'hypothesis', text: '泮塘保安与橦桦物业存在股权或高管上的关联', evidence_ids: ['E-01', 'E-02'] },
      { id: 't2', kind: 'evidence', text: '殷既明任泮塘保安监事，同时持有橦桦物业 40% 股权；本项目里两家的制作机器、保证金账户与文档属性都不相同，报价没有规律性关系', evidence_ids: ['E-01', 'E-02'] },
      { id: 't3', kind: 'conclusion', text: '有关联关系但没有看到投标行为协同，定为一般关注', evidence_ids: [] },
      { id: 't4', kind: 'missing', text: '还缺评标资料与历史项目记录，评标打分异常、约定特定中标、陪标三类没有分析', evidence_ids: [] },
    ],
    excluded_count: 2,
    excluded_notes: ['泮塘保安与橦桦物业《保安服务资质证书》后的说明文字 2 段相同，是照录资质证书的原文，不计入。'],
    judgement: { supported: 0, overruled: 0, doubtful: 1 },
  },
  runStartedAt: startedAt,
  tenderCheck: TENDER_CHECKS.f28c6d4b0e71!,
}
