/**
 * 项目五：滨江景观照明运维。只有一项弱信号：霁川照明与栖梧光电的投标文件从同一个地址上传，
 * 相隔 9 分钟，制作机器码与加密锁号各不相同。一般关注，待复核。打开项目时补跑一次分析过程。
 */
import { tz } from './catalog'
import { EvidenceBuilder, clue, group, link, material, mb, type DocRef } from './helpers'
import type { RelationGraph } from '@/lib/types/analysis'
import type { ProjectFixture } from './types'
import { TENDER_CHECKS } from './tenderChecks'

const doc = (id: string, file_name: string, bidder?: { id: string; name: string }): DocRef => ({
  id,
  file_name,
  bidder_id: bidder?.id ?? null,
  bidder_name: bidder?.name ?? null,
})

const a = { id: 'bd-a1b9-a1', name: '上海霁川照明工程有限公司' }
const b = { id: 'bd-a1b9-a2', name: '上海栖梧光电科技有限公司' }
const c = { id: 'bd-a1b9-a3', name: '上海棠棣市政设施管理有限公司' }
const d = { id: 'bd-a1b9-a4', name: '上海汀蘅环境建设有限公司' }
const e = { id: 'bd-a1b9-a5', name: '上海鹭洲照明科技有限公司' }

const TENDER = doc('dc-a1b9-01', '滨江景观照明设施运行维护服务项目招标文件.pdf')
const A_BID = doc('dc-a1b9-02', '上海霁川照明工程有限公司-投标文件.pdf', a)
const B_BID = doc('dc-a1b9-03', '上海栖梧光电科技有限公司-投标文件.pdf', b)
const C_BID = doc('dc-a1b9-04', '上海棠棣市政设施管理有限公司-投标文件.pdf', c)
const D_BID = doc('dc-a1b9-05', '上海汀蘅环境建设有限公司-投标文件.pdf', d)
const E_BID = doc('dc-a1b9-06', '上海鹭洲照明科技有限公司-投标文件.pdf', e)
const PLATFORM = doc('dc-a1b9-07', '开标记录导出表.xlsx')

const platform = {
  columns: ['序号', '投标人', '投标报价（元）', '保证金转出账户', '制作机器码', '加密锁号', '上传地址', '上传时间'],
  rows: [
    ['1', a.name, '2,864,300.00', '工商银行上海徐汇支行 1001 2276 8845 309', 'A2C8-7D31-5E90-B4F6', 'SH20261118556723', '210.22.108.34', '2026-11-28 09:22:40'],
    ['2', b.name, '2,819,600.00', '建设银行上海长宁支行 3105 8890 2213 674', 'D95B-40E6-18FA-C273', 'SH20261107789142', '210.22.108.34', '2026-11-28 09:31:40'],
    ['3', c.name, '2,902,400.00', '农业银行上海普陀支行 1902 3354 6687 120', 'E38A-92C4-B7D6-05F1', 'SH20261096543281', '124.74.36.158', '2026-11-28 09:40:12'],
    ['4', d.name, '2,786,900.00', '上海银行浦东支行 0300 7712 4469 853', '61B0-F4D9-23E8-7A5C', 'SH20261102234876', '139.168.90.227', '2026-11-28 09:48:55'],
    ['5', e.name, '2,835,700.00', '中国银行上海闵行支行 1046 2210 9938 547', 'C7E2-16B8-90A4-3D59', 'SH20261091456702', '58.34.101.76', '2026-11-28 09:55:31'],
  ],
}

const ev = new EvidenceBuilder()

/* ---------------- 关联组：霁川照明 与 栖梧光电 ---------------- */

const c1 = clue({
  rule_id: 'B1-07',
  category: 'B1',
  title: '两家投标文件从同一个地址上传',
  evidence: [
    ev.platform(PLATFORM, platform, '开标记录第 1 行', '霁川照明：上传地址 210.22.108.34，上传时间 2026-11-28 09:22:40', [[0, 6], [0, 7]]),
    ev.platform(PLATFORM, platform, '开标记录第 2 行', '栖梧光电：上传地址 210.22.108.34，上传时间 2026-11-28 09:31:40', [[1, 6], [1, 7]]),
  ],
  fact: '两家投标文件的上传地址都是 210.22.108.34，上传时间分别是 09:22:40 和 09:31:40，相隔 9 分钟；两家的制作机器码与加密锁号各不相同。',
  inference: '同一个上传地址可能属于同一栋办公楼或同一条宽带出口；制作机器不同，说明两份文件不是在同一台电脑上生成的。正文没有雷同段落，保证金账户与联系方式也不相同，目前只有这一项弱信号。',
  next_step: '向交易平台核对这个上传地址登记在哪个单位；如果属于商务楼共用出口，核对霁川照明与栖梧光电的注册地址与实际办公地址是否在同一栋楼。',
  model: { opinion: '存疑', reason: '上传地址相同有合理解释（同一楼宇、同一网络出口），制作机器与加密锁又各不相同，单独不足以定性。' },
})

const g1 = group({
  id: 'g-a1b9-1',
  bidder_ids: [a.id, b.id],
  bidder_names: [a.name, b.name],
  grade: '一般关注',
  statutory: false,
  clues: [c1],
  hardest_text: '两家投标文件从同一个地址上传',
  conclusion:
    '霁川照明与栖梧光电只有上传地址相同这一项弱信号，制作机器、加密锁、账户、联系方式与正文都没有关联，没有主体关联，定为一般关注，建议核实上传地址归属后再定。',
})

/* ---------------- 关系图谱 ---------------- */

const graph: RelationGraph = {
  nodes: [
    { id: a.id, kind: 'bidder', label: a.name, bidder_id: a.id, grade: '一般关注', sub: '报价 286.43 万元' },
    { id: b.id, kind: 'bidder', label: b.name, bidder_id: b.id, grade: '一般关注', sub: '报价 281.96 万元' },
    { id: c.id, kind: 'bidder', label: c.name, bidder_id: c.id, grade: null, sub: '报价 290.24 万元' },
    { id: d.id, kind: 'bidder', label: d.name, bidder_id: d.id, grade: null, sub: '报价 278.69 万元' },
    { id: e.id, kind: 'bidder', label: e.name, bidder_id: e.id, grade: null, sub: '报价 283.57 万元' },
  ],
  edges: [link(a.id, b.id, 'B1', [c1])],
}

const startedAt = [tz('2026-12-02T09:14:31')]

export const p5: ProjectFixture = {
  bidders: [a, b, c, d, e],
  card: {
    id: 'e5f7a1b9d038',
    name: '滨江景观照明设施运行维护服务项目',
    industry: 'lighting',
    procurement_mode: '公开招标',
    group: '园区设施管理组',
    owner: '竺文岚',
    bidder_count: 5,
    document_count: 8,
    status: 'reviewing',
    grade: '一般关注',
    group_count: 1,
    clue_count: 1,
    hardest_evidence: '两家投标文件从同一个地址上传',
    analysis_count: 1,
    last_analysis_at: startedAt[0]!,
    created_at: tz('2026-11-24T09:40:12'),
    pack: 'lighting',
    reviewed_group_count: 0,
    can_review: true,
  },
  documents: [TENDER, A_BID, B_BID, C_BID, D_BID, E_BID, PLATFORM, doc('dc-a1b9-08', '评标委员会评分汇总表.xlsx')],
  materials: [
    material({ id: TENDER.id, role: 'tender', title: '招标文件', file_name: TENDER.file_name, bidder_id: null, bidder_name: null, page_count: 78, size: mb(3.9) }, tz('2026-11-25T09:18:44')),
    material({ id: A_BID.id, role: 'bid', title: '投标文件', file_name: A_BID.file_name, bidder_id: a.id, bidder_name: a.name, page_count: 118, size: mb(16.8) }, tz('2026-11-28T14:05:21')),
    material({ id: B_BID.id, role: 'bid', title: '投标文件', file_name: B_BID.file_name, bidder_id: b.id, bidder_name: b.name, page_count: 102, size: mb(14.2) }, tz('2026-11-28T14:08:47')),
    material({ id: C_BID.id, role: 'bid', title: '投标文件', file_name: C_BID.file_name, bidder_id: c.id, bidder_name: c.name, page_count: 126, size: mb(18.9) }, tz('2026-11-28T14:12:03')),
    material({ id: D_BID.id, role: 'bid', title: '投标文件', file_name: D_BID.file_name, bidder_id: d.id, bidder_name: d.name, page_count: 94, size: mb(12.6) }, tz('2026-11-28T14:15:39')),
    material({ id: E_BID.id, role: 'bid', title: '投标文件', file_name: E_BID.file_name, bidder_id: e.id, bidder_name: e.name, page_count: 110, size: mb(15.3) }, tz('2026-11-28T14:18:52')),
    material({ id: PLATFORM.id, role: 'platform', title: '开标记录导出表', file_name: PLATFORM.file_name, bidder_id: null, bidder_name: null, page_count: 1, size: 17_860 }, tz('2026-11-28T16:07:40')),
    material({ id: 'dc-a1b9-08', role: 'evaluation', title: '评标委员会评分汇总表', file_name: '评标委员会评分汇总表.xlsx', bidder_id: null, bidder_name: null, page_count: 3, size: 41_250 }, tz('2026-12-01T09:22:16')),
  ],
  platform,
  missingKeys: ['registry', 'history'],
  analysis: {
    started_at: startedAt[0]!,
    finished_at: tz('2026-12-02T09:16:15'),
    grade: '一般关注',
    conclusion:
      '一般关注。只有一项弱信号：霁川照明与栖梧光电的投标文件从同一个地址上传、相隔 9 分钟，两家的制作机器码与加密锁号各不相同，正文也没有雷同。没有主体关联，定为一般关注，建议核实后再定。',
    groups: [g1],
    graph,
    timeline: [
      { id: 't1', kind: 'hypothesis', text: '霁川照明与栖梧光电的投标文件出自同一处', evidence_ids: ['E-01', 'E-02'] },
      { id: 't2', kind: 'evidence', text: '上传地址相同、相隔 9 分钟；制作机器码与加密锁号各不相同，正文没有雷同段落，账户与联系方式也不相同', evidence_ids: ['E-01', 'E-02'] },
      { id: 't3', kind: 'conclusion', text: '只有一项弱信号，没有主体关联，定为一般关注', evidence_ids: [] },
      { id: 't4', kind: 'missing', text: '还缺企业股东数据与历史项目记录，股东关联、约定特定中标、陪标三类没有分析', evidence_ids: [] },
    ],
    excluded_count: 8,
    excluded_notes: [
      '五家投标文件的《售后服务承诺》有 6 段相同，是照录招标文件第六章的格式条款，不计入。',
      '霁川照明与栖梧光电的灯具抢修流程有 2 段相同，是行业通用的操作条文，不计入。',
    ],
    judgement: { supported: 0, overruled: 0, doubtful: 1 },
  },
  runStartedAt: startedAt,
  tenderCheck: TENDER_CHECKS.e5f7a1b9d038!,
  simulateRunOnOpen: true,
}
