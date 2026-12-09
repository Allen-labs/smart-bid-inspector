/**
 * 项目四：教学楼修缮工程。材料齐全的干净项目：已分析的七类特征里没有命中，未发现异常，已完成。
 * 相似段落都是照录招标文件、软件默认值或同一家打印装订，逐条排除；历史项目记录还缺，两类未分析。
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

const a = { id: 'bd-8e2f-a1', name: '上海岑蔚建筑装饰工程有限公司' }
const b = { id: 'bd-8e2f-a2', name: '上海旻壑建设工程有限公司' }
const c = { id: 'bd-8e2f-a3', name: '上海拓沣建筑科技有限公司' }
const d = { id: 'bd-8e2f-a4', name: '上海聿修装饰工程有限公司' }
const e = { id: 'bd-8e2f-a5', name: '上海泓澈建筑工程有限公司' }
const f = { id: 'bd-8e2f-a6', name: '上海砚臣建设发展有限公司' }

const TENDER = doc('dc-8e2f-01', '培训中心教学楼修缮工程招标文件.pdf')
const A_BID = doc('dc-8e2f-02', '上海岑蔚建筑装饰工程有限公司-投标文件.pdf', a)
const B_BID = doc('dc-8e2f-03', '上海旻壑建设工程有限公司-投标文件.pdf', b)
const C_BID = doc('dc-8e2f-04', '上海拓沣建筑科技有限公司-投标文件.pdf', c)
const D_BID = doc('dc-8e2f-05', '上海聿修装饰工程有限公司-投标文件.pdf', d)
const E_BID = doc('dc-8e2f-06', '上海泓澈建筑工程有限公司-投标文件.pdf', e)
const F_BID = doc('dc-8e2f-07', '上海砚臣建设发展有限公司-投标文件.pdf', f)
const PLATFORM = doc('dc-8e2f-08', '开标记录导出表.xlsx')
const SNAPSHOT = doc('dc-8e2f-09', '企业股东与高管信息快照.xlsx')

const platform = {
  columns: ['序号', '投标人', '投标报价（元）', '保证金转出账户', '制作机器码', '加密锁号', '上传地址', '上传时间'],
  rows: [
    ['1', a.name, '4,821,600.00', '工商银行上海普陀支行 1001 3308 9214 657', '7C42-D1E8-96A0-3B57', 'SH20261089214376', '101.87.53.218', '2026-11-28 09:02:14'],
    ['2', b.name, '4,795,300.00', '建设银行上海杨浦支行 3105 6672 0849 132', '28AF-53C7-B0E4-61D8', 'SH20261105672849', '114.88.29.167', '2026-11-28 09:10:37'],
    ['3', c.name, '4,903,750.00', '中国银行上海静安支行 1048 0157 9936 820', 'E93B-60D2-4A18-F7C5', 'SH20261093780512', '139.175.62.204', '2026-11-28 09:19:48'],
    ['4', d.name, '4,748,900.00', '招商银行上海长宁支行 7530 8264 4107 596', '16D8-C5A3-72F9-E04B', 'SH20261100873625', '117.142.88.53', '2026-11-28 09:28:03'],
    ['5', e.name, '4,866,200.00', '农业银行上海闵行支行 1907 4491 2358 703', 'B57F-98E1-03C6-2A84', 'SH20261112105893', '124.79.40.96', '2026-11-28 09:36:52'],
    ['6', f.name, '4,812,000.00', '上海银行虹口支行 0300 6623 8804 197', '80E4-2B96-DA57-1C30', 'SH20261097841602', '210.22.155.71', '2026-11-28 09:45:29'],
  ],
}

const graph: RelationGraph = {
  nodes: [
    { id: a.id, kind: 'bidder', label: a.name, bidder_id: a.id, grade: null, sub: '报价 482.16 万元' },
    { id: b.id, kind: 'bidder', label: b.name, bidder_id: b.id, grade: null, sub: '报价 479.53 万元' },
    { id: c.id, kind: 'bidder', label: c.name, bidder_id: c.id, grade: null, sub: '报价 490.38 万元' },
    { id: d.id, kind: 'bidder', label: d.name, bidder_id: d.id, grade: null, sub: '报价 474.89 万元' },
    { id: e.id, kind: 'bidder', label: e.name, bidder_id: e.id, grade: null, sub: '报价 486.62 万元' },
    { id: f.id, kind: 'bidder', label: f.name, bidder_id: f.id, grade: null, sub: '报价 481.20 万元' },
  ],
  edges: [],
}

const startedAt = [tz('2026-12-01T11:05:41')]

export const p4: ProjectFixture = {
  bidders: [a, b, c, d, e, f],
  card: {
    id: 'd40b8e2fa6c15',
    name: '培训中心教学楼修缮工程',
    industry: 'repair_works',
    procurement_mode: '公开招标',
    group: '后勤保障组',
    owner: '竺文岚',
    bidder_count: 6,
    document_count: 10,
    status: 'done',
    grade: '未发现异常',
    group_count: 0,
    clue_count: 0,
    hardest_evidence: null,
    analysis_count: 1,
    last_analysis_at: startedAt[0]!,
    created_at: tz('2026-11-05T15:06:52'),
    pack: 'repair_works',
    reviewed_group_count: 0,
    can_review: true,
  },
  documents: [TENDER, A_BID, B_BID, C_BID, D_BID, E_BID, F_BID, PLATFORM, SNAPSHOT, doc('dc-8e2f-10', '评标委员会评分汇总表.xlsx')],
  materials: [
    material({ id: TENDER.id, role: 'tender', title: '招标文件', file_name: TENDER.file_name, bidder_id: null, bidder_name: null, page_count: 72, size: mb(3.6) }, tz('2026-11-06T10:02:47')),
    material({ id: A_BID.id, role: 'bid', title: '投标文件', file_name: A_BID.file_name, bidder_id: a.id, bidder_name: a.name, page_count: 118, size: mb(17.4) }, tz('2026-11-28T14:03:26')),
    material({ id: B_BID.id, role: 'bid', title: '投标文件', file_name: B_BID.file_name, bidder_id: b.id, bidder_name: b.name, page_count: 104, size: mb(15.8) }, tz('2026-11-28T14:06:52')),
    material({ id: C_BID.id, role: 'bid', title: '投标文件', file_name: C_BID.file_name, bidder_id: c.id, bidder_name: c.name, page_count: 132, size: mb(20.2) }, tz('2026-11-28T14:10:15')),
    material({ id: D_BID.id, role: 'bid', title: '投标文件', file_name: D_BID.file_name, bidder_id: d.id, bidder_name: d.name, page_count: 98, size: mb(14.6) }, tz('2026-11-28T14:13:40')),
    material({ id: E_BID.id, role: 'bid', title: '投标文件', file_name: E_BID.file_name, bidder_id: e.id, bidder_name: e.name, page_count: 110, size: mb(16.3) }, tz('2026-11-28T14:17:08')),
    material({ id: F_BID.id, role: 'bid', title: '投标文件', file_name: F_BID.file_name, bidder_id: f.id, bidder_name: f.name, page_count: 122, size: mb(18.1) }, tz('2026-11-28T14:20:34')),
    material({ id: PLATFORM.id, role: 'platform', title: '开标记录导出表', file_name: PLATFORM.file_name, bidder_id: null, bidder_name: null, page_count: 1, size: 20_540 }, tz('2026-11-28T15:04:11')),
    material({ id: SNAPSHOT.id, role: 'platform', title: '企业股东与高管信息快照', file_name: SNAPSHOT.file_name, bidder_id: null, bidder_name: null, page_count: 6, size: 28_340 }, tz('2026-11-29T09:31:08')),
    material({ id: 'dc-8e2f-10', role: 'evaluation', title: '评标委员会评分汇总表', file_name: '评标委员会评分汇总表.xlsx', bidder_id: null, bidder_name: null, page_count: 4, size: 46_880 }, tz('2026-11-30T10:18:23')),
  ],
  platform,
  missingKeys: ['history'],
  analysis: {
    started_at: startedAt[0]!,
    finished_at: tz('2026-12-01T11:07:25'),
    grade: '未发现异常',
    conclusion:
      '未发现异常。已分析的七类特征里没有命中：六家投标文件的制作人、制作机器、联系方式、保证金账户与报价各不相同，股东与高管也没有交叉；正文相似处经判断都属于照录招标文件或投标制作软件的默认素材。',
    groups: [],
    graph,
    timeline: [
      { id: 't1', kind: 'hypothesis', text: '六家投标文件互相比对，排查同源编制、文字雷同、联系人交叉与报价串通', evidence_ids: [] },
      { id: 't2', kind: 'evidence', text: '六家的文档属性、制作机器码、加密锁号、上传地址与保证金账户互不相同；项目负责人与联系电话没有交叉，股东与高管也没有交叉', evidence_ids: [] },
      { id: 't3', kind: 'evidence', text: '正文比对出 19 处相似，分别是照录招标文件的强制性条款、投标制作软件的默认值和同一家打印装订，一一排除', evidence_ids: [] },
      { id: 't4', kind: 'conclusion', text: '没有关联组，未发现异常', evidence_ids: [] },
      { id: 't5', kind: 'missing', text: '还缺历史项目记录，约定特定中标、陪标两类没有分析', evidence_ids: [] },
    ],
    excluded_count: 19,
    excluded_notes: [
      '六家投标文件的安全生产、文明施工条款共 14 段雷同，均为照录招标文件第三章的强制性要求，不计入。',
      '3 家投标文件的作者、公司属性相同，都是投标制作软件的默认值，不计入。',
      '2 家投标文件的装订单位相同（同一家打印店），打印装订不构成关联，不计入。',
    ],
    judgement: { supported: 0, overruled: 0, doubtful: 0 },
  },
  runStartedAt: startedAt,
  tenderCheck: TENDER_CHECKS.d40b8e2fa6c15!,
}
