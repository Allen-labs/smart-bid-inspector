/**
 * 项目二：员工办公电脑采购。行为异常叠加的情形，疑似异常，待复核。
 * 笃行信息与珂玥数码的实施与服务方案有 12 段整段雷同，三项分项报价恰好相差 3.00%，
 * 投标文件又从同一个地址上传；没有人员、账户、股权上的主体关联。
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

const a = { id: 'bd-2d4a-a1', name: '上海笃行信息科技有限公司' }
const b = { id: 'bd-2d4a-a2', name: '上海珂玥数码科技有限公司' }
const c = { id: 'bd-2d4a-a3', name: '上海砺岳智能科技有限公司' }
const d = { id: 'bd-2d4a-a4', name: '上海穗禾电子科技有限公司' }
const e = { id: 'bd-2d4a-a5', name: '上海翊沣信息科技有限公司' }

const TENDER = doc('dc-2d4a-01', '员工办公笔记本电脑及台式机采购项目招标文件.pdf')
const A_BID = doc('dc-2d4a-02', '上海笃行信息科技有限公司-投标文件.pdf', a)
const B_BID = doc('dc-2d4a-03', '上海珂玥数码科技有限公司-投标文件.docx', b)
const C_BID = doc('dc-2d4a-04', '上海砺岳智能科技有限公司-投标文件.pdf', c)
const D_BID = doc('dc-2d4a-05', '上海穗禾电子科技有限公司-投标文件.docx', d)
const E_BID = doc('dc-2d4a-06', '上海翊沣信息科技有限公司-投标文件.pdf', e)
const PLATFORM = doc('dc-2d4a-07', '开标记录导出表.xlsx')

const platform = {
  columns: ['序号', '投标人', '台式计算机（元）', '笔记本电脑（元）', '显示器（元）', '投标总报价（元）', '保证金转出账户', '制作机器码', '加密锁号', '上传地址', '上传时间'],
  rows: [
    ['1', a.name, '1,486,000.00', '2,190,000.00', '316,400.00', '3,992,400.00', '农业银行上海五角场支行 1901 7200 4488 513', 'A61C-2F94-D038-71B5', 'SH20261104583217', '140.207.94.52', '2026-11-25 09:04:12'],
    ['2', b.name, '1,441,420.00', '2,124,300.00', '306,908.00', '3,872,628.00', '浦发银行上海徐汇支行 3100 6642 8830 275', 'B93E-51D7-08AC-4E62', 'SH20261098264105', '140.207.94.52', '2026-11-25 09:30:12'],
    ['3', c.name, '1,502,400.00', '2,241,600.00', '324,500.00', '4,068,500.00', '中国银行上海杨浦支行 1044 3387 9021 664', 'C75A-9B02-3FD1-88E4', 'SH20261107419068', '117.136.38.201', '2026-11-25 09:42:35'],
    ['4', d.name, '1,521,700.00', '2,268,300.00', '332,800.00', '4,122,800.00', '交通银行上海虹口支行 6222 0845 1173 902', 'D208-44F6-B7C9-19A3', 'SH20261096330577', '222.73.11.146', '2026-11-25 09:51:08'],
    ['5', e.name, '1,468,900.00', '2,169,500.00', '312,900.00', '3,951,300.00', '建设银行上海普陀支行 3105 9921 6648 340', 'E6B4-73A8-52D0-9F17', 'SH20261101876294', '101.95.120.77', '2026-11-25 10:03:41'],
  ],
}

const ev = new EvidenceBuilder()

/* ---------------- 关联组：笃行信息 与 珂玥数码 ---------------- */

const c1 = clue({
  rule_id: 'B3-01',
  category: 'B3',
  title: '两家的实施与服务方案有 12 段文字完全相同',
  evidence: [
    ev.text(A_BID, 52, '设备到货后先在待检区通电验收，逐台核对序列号与出厂配置，确认与投标响应表一致后，由实施工程师按工位分布分批安装，安装完成后统一加装终端安全管理客户端并纳入运维台账，全过程留存影像资料备查。', {
      heading: '2.3 设备到货验收与部署',
      before: ['本项目配备 4 名实施工程师，按楼层分两批完成部署，每批工期不超过 3 个工作日。'],
      after: ['部署完成后出具《设备安装确认单》，由采购人指定管理员逐台签字确认。'],
    }),
    ev.text(B_BID, 47, '设备到货后先在待检区通电验收，逐台核对序列号与出厂配置，确认与投标响应表一致后，由实施工程师按工位分布分批安装，安装完成后统一加装终端安全管理客户端并纳入运维台账，全过程留存影像资料备查。', {
      heading: '3.2 设备部署与初始化',
      before: ['实施团队在设备到货前完成机房与工位勘察，预分配安装位置并备齐线缆辅料。'],
      after: ['交付验收前完成设备序列号台账移交，同步提供出厂配置清单。'],
    }),
  ],
  grade: '疑似异常',
  fact: '笃行信息与珂玥数码投标文件的《实施与服务方案》章节里有 12 段文字完全相同，最长一段 386 字；这些段落在招标文件里找不到，属于自主撰写的内容。',
  inference: '两家各自独立编写的方案出现 12 段整段雷同，通常说明出自同一份底稿，或互相参照过。雷同段落紧挨着产品参数表，也存在两家围绕同一份厂商参数表各自扩写、写法趋同的可能。',
  next_step: '调取两家投标文件里这 12 段所在章节的编辑记录，比对各段的写入时间；请两家分别提供实施与服务方案的编写人名单。',
  model: { opinion: '存疑', reason: '雷同段落是围绕产品参数表展开的实施步骤，存在两家按同一份参数表各自扩写的可能；强规则命中、模型存疑，定为疑似异常。' },
})

const c2 = clue({
  rule_id: 'B3-06',
  category: 'B3',
  title: '珂玥的三项分项报价都恰好比笃行低 3.00%',
  evidence: [
    ev.platform(PLATFORM, platform, '开标记录第 1 行', '笃行信息：台式计算机 1,486,000.00 元，笔记本电脑 2,190,000.00 元，显示器 316,400.00 元，总报价 3,992,400.00 元', [[0, 2], [0, 3], [0, 4], [0, 5]]),
    ev.platform(PLATFORM, platform, '开标记录第 2 行', '珂玥数码：台式计算机 1,441,420.00 元，笔记本电脑 2,124,300.00 元，显示器 306,908.00 元，总报价 3,872,628.00 元', [[1, 2], [1, 3], [1, 4], [1, 5]]),
  ],
  fact: '开标一览表里，珂玥数码的台式计算机、笔记本电脑、显示器三项报价分别是 1,441,420 元、2,124,300 元、306,908 元，均为笃行信息同类报价（1,486,000 元、2,190,000 元、316,400 元）的 97%，恰好低 3.00%；投标总报价 3,872,628 元对 3,992,400 元，也恰好低 3.00%。',
  inference: '三项分项报价与总价按同一个比例取值，更像两家按同一份成本测算表报价、其中一家统一让利 3 个百分点。也可能是两家定价思路接近的巧合，单看报价规律不能定性。',
  next_step: '调取两家投标报价的成本测算表，比对台式机、笔记本、显示器三项的单价构成与折扣计算方式。',
  model: { opinion: '存疑', reason: '分项报价恰好同比例相差 3.00%，有共用同一份成本测算表的可能，但也不能排除巧合，单凭报价规律不足以定性。' },
})

const c3 = clue({
  rule_id: 'B1-07',
  category: 'B1',
  title: '两家投标文件从同一个地址上传',
  evidence: [
    ev.platform(PLATFORM, platform, '开标记录第 1 行', '笃行信息：上传地址 140.207.94.52，上传时间 2026-11-25 09:04:12', [[0, 9], [0, 10]]),
    ev.platform(PLATFORM, platform, '开标记录第 2 行', '珂玥数码：上传地址 140.207.94.52，上传时间 2026-11-25 09:30:12', [[1, 9], [1, 10]]),
  ],
  fact: '两家投标文件的上传地址都是 140.207.94.52，上传时间分别是 09:04:12 和 09:30:12，相隔 26 分钟；两家的制作机器码与加密锁号各不相同。',
  inference: '同一个上传地址可能属于同一栋办公楼或同一条宽带出口；制作机器不同，说明两份文件不是在同一台电脑上生成的。单独看是弱信号，要与文字雷同、报价规律放在一起看。',
  next_step: '向交易平台核对这个上传地址登记在哪个单位；如果属于商务楼共用出口，再核对两家的注册地址与实际办公地址是否在同一栋楼。',
  model: { opinion: '存疑', reason: '同一出口地址有合理解释（同一楼宇、同一网络出口），单独不足以定性，结合其他线索看待。' },
})

const g1 = group({
  id: 'g-2d4a-1',
  bidder_ids: [a.id, b.id],
  bidder_names: [a.name, b.name],
  grade: '疑似异常',
  statutory: false,
  clues: [c1, c2, c3],
  hardest_text: '两家投标文件的实施与服务方案有 12 段雷同',
  conclusion:
    '笃行信息与珂玥数码的实施与服务方案有 12 段整段雷同，三项分项报价恰好相差 3.00%，投标文件又从同一个地址上传。三类行为异常并存，但没有人员、账户、股权上的主体关联，定为疑似异常。',
})

/* ---------------- 关系图谱 ---------------- */

const N_PRICE = 'n-price'

const graph: RelationGraph = {
  nodes: [
    { id: a.id, kind: 'bidder', label: a.name, bidder_id: a.id, grade: '疑似异常', sub: '报价 399.24 万元' },
    { id: b.id, kind: 'bidder', label: b.name, bidder_id: b.id, grade: '疑似异常', sub: '报价 387.26 万元' },
    { id: c.id, kind: 'bidder', label: c.name, bidder_id: c.id, grade: null, sub: '报价 406.85 万元' },
    { id: d.id, kind: 'bidder', label: d.name, bidder_id: d.id, grade: null, sub: '报价 412.28 万元' },
    { id: e.id, kind: 'bidder', label: e.name, bidder_id: e.id, grade: null, sub: '报价 395.13 万元' },
    { id: N_PRICE, kind: 'price', label: '三项均低 3.00%', sub: '珂玥分项报价对笃行' },
  ],
  edges: [
    link(a.id, b.id, 'B3', [c1, c2]),
    link(a.id, b.id, 'B1', [c3]),
    link(a.id, N_PRICE, 'B3', [c2]),
    link(b.id, N_PRICE, 'B3', [c2]),
  ],
}

const startedAt = [tz('2026-12-06T10:18:26')]

export const p2: ProjectFixture = {
  bidders: [a, b, c, d, e],
  card: {
    id: 'b7e2d4a09c15',
    name: '员工办公笔记本电脑及台式机采购项目',
    industry: 'it_equipment',
    procurement_mode: '公开招标',
    group: '采购一组',
    owner: '竺文岚',
    bidder_count: 5,
    document_count: 7,
    status: 'reviewing',
    grade: '疑似异常',
    group_count: 1,
    clue_count: 3,
    hardest_evidence: '两家技术方案有 12 段雷同',
    analysis_count: 1,
    last_analysis_at: startedAt[0]!,
    created_at: tz('2026-11-12T09:20:44'),
    pack: 'it_equipment',
    reviewed_group_count: 0,
    can_review: true,
  },
  documents: [TENDER, A_BID, B_BID, C_BID, D_BID, E_BID, PLATFORM],
  materials: [
    material({ id: TENDER.id, role: 'tender', title: '招标文件', file_name: TENDER.file_name, bidder_id: null, bidder_name: null, page_count: 54, size: mb(2.9) }, tz('2026-11-13T10:14:52')),
    material({ id: A_BID.id, role: 'bid', title: '投标文件', file_name: A_BID.file_name, bidder_id: a.id, bidder_name: a.name, page_count: 108, size: mb(11.2) }, tz('2026-11-25T14:06:39')),
    material({ id: B_BID.id, role: 'bid', title: '投标文件', file_name: B_BID.file_name, bidder_id: b.id, bidder_name: b.name, page_count: 96, size: mb(6.8) }, tz('2026-11-25T14:09:22')),
    material({ id: C_BID.id, role: 'bid', title: '投标文件', file_name: C_BID.file_name, bidder_id: c.id, bidder_name: c.name, page_count: 112, size: mb(12.1) }, tz('2026-11-25T14:12:47')),
    material({ id: D_BID.id, role: 'bid', title: '投标文件', file_name: D_BID.file_name, bidder_id: d.id, bidder_name: d.name, page_count: 88, size: mb(5.9) }, tz('2026-11-25T14:15:03')),
    material({ id: E_BID.id, role: 'bid', title: '投标文件', file_name: E_BID.file_name, bidder_id: e.id, bidder_name: e.name, page_count: 104, size: mb(10.6) }, tz('2026-11-25T14:18:29')),
    material({ id: PLATFORM.id, role: 'platform', title: '开标记录导出表', file_name: PLATFORM.file_name, bidder_id: null, bidder_name: null, page_count: 1, size: 17_920 }, tz('2026-11-25T15:05:33')),
  ],
  platform,
  missingKeys: ['evaluation', 'registry', 'history'],
  analysis: {
    started_at: startedAt[0]!,
    finished_at: tz('2026-12-06T10:20:10'),
    grade: '疑似异常',
    conclusion:
      '疑似异常。最充分的一组是笃行信息与珂玥数码：实施与服务方案有 12 段整段雷同，台式机、笔记本、显示器三项分项报价恰好相差 3.00%，投标文件又从同一个地址上传；没有人员、账户、股权上的主体关联，其余三家没有发现异常。',
    groups: [g1],
    graph,
    timeline: [
      { id: 't1', kind: 'hypothesis', text: '笃行信息与珂玥数码的投标文件出自同一份底稿', evidence_ids: ['E-01', 'E-02'] },
      { id: 't2', kind: 'evidence', text: '实施与服务方案 12 段整段雷同，三项分项报价恰好低 3.00%，投标文件从同一个地址上传、相隔 26 分钟', evidence_ids: ['E-01', 'E-02', 'E-03', 'E-04', 'E-05', 'E-06'] },
      { id: 't3', kind: 'conclusion', text: '笃行信息与珂玥数码：疑似异常，没有主体关联', evidence_ids: [] },
      { id: 't4', kind: 'missing', text: '还缺评标资料、企业股东数据与历史项目记录，评标打分异常、股东关联、约定特定中标、陪标四类没有分析', evidence_ids: [] },
    ],
    excluded_count: 146,
    excluded_notes: [
      '笃行信息与珂玥数码的产品说明章节有 109 段高度相似，是同一厂商公开的产品介绍，不计入。',
      '两家技术参数响应表有 37 段相同，是照录招标文件第五章的技术参数要求，不计入。',
      '两家文档属性的作者都是 administrator，是软件默认值，不计入。',
    ],
    judgement: { supported: 0, overruled: 0, doubtful: 3 },
  },
  runStartedAt: startedAt,
  tenderCheck: TENDER_CHECKS.b7e2d4a09c15!,
}
