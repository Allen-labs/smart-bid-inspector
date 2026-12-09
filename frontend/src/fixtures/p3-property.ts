/**
 * 项目三：总部大楼物业服务。投标文件不全，没有可比对的对象，暂无法评级，待补数据。
 * 四家投标人里只有沁葩楼宇的投标文件带文字层，仟陌与皎延是纯扫描件，洵美还没有上传。
 */
import { tz } from './catalog'
import { material, mb, type DocRef } from './helpers'
import type { RelationGraph } from '@/lib/types/analysis'
import type { ProjectFixture } from './types'
import { TENDER_CHECKS } from './tenderChecks'

const doc = (id: string, file_name: string, bidder?: { id: string; name: string }): DocRef => ({
  id,
  file_name,
  bidder_id: bidder?.id ?? null,
  bidder_name: bidder?.name ?? null,
})

const a = { id: 'bd-6f3e-a1', name: '上海沁葩楼宇服务有限公司' }
const b = { id: 'bd-6f3e-a2', name: '上海仟陌物业管理有限公司' }
const c = { id: 'bd-6f3e-a3', name: '上海皎延实业有限公司' }
const d = { id: 'bd-6f3e-a4', name: '上海洵美环境服务有限公司' }

const TENDER = doc('dc-6f3e-01', '集团总部大楼物业服务采购项目招标文件.pdf')
const A_BID = doc('dc-6f3e-02', '上海沁葩楼宇服务有限公司-投标文件.pdf', a)
const B_BID = doc('dc-6f3e-03', '上海仟陌物业管理有限公司-投标文件（扫描件）.pdf', b)
const C_BID = doc('dc-6f3e-04', '上海皎延实业有限公司-投标文件（扫描件）.pdf', c)
const PLATFORM = doc('dc-6f3e-05', '开标记录导出表.xlsx')

const platform = {
  columns: ['序号', '投标人', '投标报价（元）', '保证金转出账户', '制作机器码', '加密锁号', '上传地址', '上传时间'],
  rows: [
    ['1', a.name, '3,864,000.00', '上海银行浦江支行 0300 8842 1106 537', '4B8E-20C1-D6A3-79F0', 'SH20261102384756', '101.86.63.241', '2026-12-02 09:12:26'],
    ['2', b.name, '3,792,000.00', '农业银行上海静安支行 1908 4416 7753 028', '9A15-C7E3-40B8-26D9', 'SH20261099561342', '114.80.192.57', '2026-12-02 09:21:48'],
    ['3', c.name, '3,915,000.00', '工商银行上海黄浦支行 1002 6671 0294 485', 'F37D-84A9-15C6-E02B', 'SH20261108762091', '116.247.35.108', '2026-12-02 09:33:12'],
    ['4', d.name, '3,748,000.00', '建设银行上海虹口支行 3105 2290 8837 164', '58C2-E9B7-03D4-8A16', 'SH20261094187205', '139.226.88.170', '2026-12-02 09:47:35'],
  ],
}

const graph: RelationGraph = {
  nodes: [
    { id: a.id, kind: 'bidder', label: a.name, bidder_id: a.id, grade: null, sub: '报价 386.40 万元' },
    { id: b.id, kind: 'bidder', label: b.name, bidder_id: b.id, grade: null, sub: '报价 379.20 万元' },
    { id: c.id, kind: 'bidder', label: c.name, bidder_id: c.id, grade: null, sub: '报价 391.50 万元' },
    { id: d.id, kind: 'bidder', label: d.name, bidder_id: d.id, grade: null, sub: '报价 374.80 万元' },
  ],
  edges: [],
}

const startedAt = [tz('2026-12-05T16:31:12')]

export const p3: ProjectFixture = {
  bidders: [a, b, c, d],
  card: {
    id: 'c91a6f3e7d02',
    name: '集团总部大楼物业服务采购项目',
    industry: 'property_service',
    procurement_mode: '公开招标',
    group: '采购二组',
    owner: '竺文岚',
    bidder_count: 4,
    document_count: 5,
    status: 'missing_data',
    grade: '暂无法评级',
    group_count: 0,
    clue_count: 0,
    hardest_evidence: '只有 1 家投标文件可以比对',
    analysis_count: 1,
    last_analysis_at: startedAt[0]!,
    created_at: tz('2026-11-19T10:31:18'),
    pack: 'property_service',
    reviewed_group_count: 0,
    can_review: true,
  },
  documents: [TENDER, A_BID, B_BID, C_BID, PLATFORM],
  materials: [
    material({ id: TENDER.id, role: 'tender', title: '招标文件', file_name: TENDER.file_name, bidder_id: null, bidder_name: null, page_count: 68, size: mb(3.1) }, tz('2026-11-20T09:15:22')),
    material({ id: A_BID.id, role: 'bid', title: '投标文件', file_name: A_BID.file_name, bidder_id: a.id, bidder_name: a.name, page_count: 96, size: mb(8.7) }, tz('2026-12-02T14:02:18')),
    material({ id: B_BID.id, role: 'bid', title: '投标文件（扫描件）', file_name: B_BID.file_name, bidder_id: b.id, bidder_name: b.name, page_count: 118, size: mb(24.6), parse_status: 'failed' }, tz('2026-12-02T14:05:47')),
    material({ id: C_BID.id, role: 'bid', title: '投标文件（扫描件）', file_name: C_BID.file_name, bidder_id: c.id, bidder_name: c.name, page_count: 102, size: mb(21.3), parse_status: 'failed' }, tz('2026-12-02T14:08:31')),
    material({ id: PLATFORM.id, role: 'platform', title: '开标记录导出表', file_name: PLATFORM.file_name, bidder_id: null, bidder_name: null, page_count: 1, size: 16_720 }, tz('2026-12-02T13:40:05')),
  ],
  platform,
  missingKeys: ['bids', 'scan', 'evaluation', 'registry', 'history'],
  analysis: {
    started_at: startedAt[0]!,
    finished_at: tz('2026-12-05T16:32:56'),
    grade: '暂无法评级',
    conclusion:
      '暂无法评级。四家投标人里只有沁葩楼宇的投标文件带文字层，仟陌与皎延是纯扫描件、洵美还没有上传，没有可以互相比对的对象。补齐材料后重新分析。',
    groups: [],
    graph,
    timeline: [
      { id: 't1', kind: 'hypothesis', text: '四家投标文件互相比对，找同源编制与文字雷同', evidence_ids: [] },
      { id: 't2', kind: 'evidence', text: '只读到沁葩楼宇 1 家带文字层的投标文件；仟陌与皎延是纯扫描件，认不出文字', evidence_ids: [] },
      { id: 't3', kind: 'conclusion', text: '没有可以互相比对的对象，暂无法评级', evidence_ids: [] },
      { id: 't4', kind: 'missing', text: '还缺 3 家投标文件，其中 2 份需要文字识别', evidence_ids: [] },
    ],
    excluded_count: 0,
    excluded_notes: [],
    judgement: null,
  },
  runStartedAt: startedAt,
  tenderCheck: TENDER_CHECKS.c91a6f3e7d02!,
}
