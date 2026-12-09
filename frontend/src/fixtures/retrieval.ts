/**
 * 检索平台夹具：检索源（可用、需要凭据、只能人工查询三种状态）与检索结果（按项目、按企业查看）。
 * 检索源名称用公开数据来源的类别名；人工查询的结果登记存证文件。
 */
import type { RetrievalPlatform, RetrievalRecord, RetrievalSource } from '@/lib/types/agent'
import { tz } from './catalog'

/* ---------------------------------- 检索源 ---------------------------------- */

export const SOURCES: RetrievalSource[] = [
  {
    id: 'src-history',
    name: '本单位历史中标记录',
    group: '历史中标',
    provides: '本单位近三年的中标项目、中标金额与中标人名单',
    status: 'available',
    detail: '已接入本单位合同台账，分析陪标与约定特定中标时自动取数。每周同步一次，也可以手动同步。',
    coverage: '本单位 2024 年以来的全部中标记录',
    last_run_at: tz('2026-12-05T07:30:00'),
  },
  {
    id: 'src-supplier',
    name: '本单位投标人准入库',
    group: '其他',
    provides: '已准入投标人的名单、准入时间与准入资料清单',
    status: 'available',
    detail: '准入库数据在本单位内网，开库即用。投标人的准入资料可以辅助判断关联关系。',
    coverage: '本单位完成准入登记的全部投标人',
    last_run_at: tz('2026-12-06T07:30:00'),
  },
  {
    id: 'src-registry-snapshot',
    name: '已导入的企业登记信息快照',
    group: '股东高管',
    provides: '企业股东、高管、持股比例与登记状态',
    status: 'available',
    detail: '快照由经办人从公示系统导出后导入，导入时记数据截至日期。投标截止后新增的变更要重新导入，分析股东关联时以快照为准并注明来源。',
    coverage: '本项目各投标人，以已导入的快照为准',
    last_run_at: tz('2026-12-04T16:20:00'),
  },
  {
    id: 'src-credit-api',
    name: '企业征信数据接口',
    group: '信用',
    provides: '企业信用评分、欠税记录与经营异常记录',
    status: 'needs_credentials',
    detail: '接口地址已就绪，缺访问凭据。点「配置凭据」录入征信机构给的密钥，保存后这一源即可自动取数；密钥只显示末四位。',
    coverage: '全国企业，按统一社会信用代码检索',
    last_run_at: null,
  },
  {
    id: 'src-business-api',
    name: '工商登记数据接口',
    group: '企业工商',
    provides: '工商登记、股东与高管的变更记录',
    status: 'needs_credentials',
    detail: '需要先向登记数据服务商申请访问凭据。拿到密钥后点「配置凭据」录入；接入前可继续用「已导入的企业登记信息快照」代替。',
    coverage: '全国企业，实时更新',
    last_run_at: null,
  },
  {
    id: 'src-bidding-api',
    name: '招投标数据接口',
    group: '历史中标',
    provides: '全国公开招标的中标公告与投标记录',
    status: 'needs_credentials',
    detail: '需要凭据并按次计费，开通前先在服务商处购买套餐。拿到密钥后点「配置凭据」录入，并设一个每次分析的调用上限。',
    coverage: '以数据服务商的目录为准',
    last_run_at: null,
  },
  {
    id: 'src-gsxt',
    name: '国家企业信用信息公示系统',
    group: '企业工商',
    provides: '企业登记信息、股东、高管与行政处罚',
    status: 'manual',
    detail: '没有开放接口：在公示系统按企业名查到结果后，点「登记结果」把查到什么、数据截至哪天、存证文件名录进来，复核时可直接引用。',
    coverage: '全国企业，公开信息',
    last_run_at: null,
  },
  {
    id: 'src-creditchina',
    name: '信用中国',
    group: '信用',
    provides: '行政处罚、失信被执行人与严重失信名单',
    status: 'manual',
    detail: '没有开放接口：在信用中国查到失信记录后，点「登记结果」录入；这条是主体关联之外的辅助信号。',
    coverage: '全国企业',
    last_run_at: null,
  },
  {
    id: 'src-court-execution',
    name: '中国执行信息公开网',
    group: '司法涉诉',
    provides: '被执行人、失信被执行人与限制消费人员信息',
    status: 'manual',
    detail: '没有开放接口：查完点「登记结果」录入。执行信息要记数据截至日期，超过三个月的重新查一次。',
    coverage: '全国法院的执行案件',
    last_run_at: null,
  },
  {
    id: 'src-construction',
    name: '全国建筑市场监管公共服务平台',
    group: '资质',
    provides: '建筑业企业资质、注册人员与项目业绩',
    status: 'manual',
    detail: '没有开放接口：查完点「登记结果」录入。工程修缮类项目用它核对建造师与资质证书的归属。',
    coverage: '全国建筑业企业与注册人员',
    last_run_at: null,
  },
  {
    id: 'src-shanghai-platform',
    name: '上海市公共资源交易平台',
    group: '其他',
    provides: '本市招标公告、开标记录与中标结果',
    status: 'manual',
    detail: '没有开放接口：查完点「登记结果」录入，用来补平台导出表之外的开标信息。',
    coverage: '上海市接入的交易项目',
    last_run_at: null,
  },
  {
    id: 'src-ccc',
    name: '中国招标投标公共服务平台',
    group: '历史中标',
    provides: '全国招标公告与中标公示的汇总检索',
    status: 'manual',
    detail: '没有开放接口：查完点「登记结果」录入。跨地区项目的投标人历史投标记录在这里查。',
    coverage: '各交易平台推送的公开项目',
    last_run_at: null,
  },
  {
    id: 'src-judgement',
    name: '裁判文书检索',
    group: '司法涉诉',
    provides: '涉诉案件的判决书与裁定书',
    status: 'manual',
    detail: '没有开放接口：查完点「登记结果」录入。重点看围标串标相关的行政处罚与刑事判决。',
    coverage: '公开裁判文书',
    last_run_at: null,
  },
]

/* ---------------------------------- 检索结果 ---------------------------------- */

const PROJECTS = {
  a41c: { id: 'a41c0f7e9b21', name: '2026年度园区路灯及景观照明养护工程' },
  b7e2: { id: 'b7e2d4a09c15', name: '员工办公笔记本电脑及台式机采购项目' },
  f28c: { id: 'f28c6d4b0e71', name: '数据园区安保服务采购项目' },
  d40b: { id: 'd40b8e2fa6c15', name: '培训中心教学楼修缮工程' },
  e5f7: { id: 'e5f7a1b9d038', name: '滨江景观照明设施运行维护服务项目' },
}

const auto = (
  id: string,
  at: string,
  project: { id: string; name: string } | null,
  company: string,
  source_name: string,
  data_as_of: string | null,
  summary: string,
): RetrievalRecord => ({ id, at, kind: 'auto', project_id: project?.id ?? null, project_name: project?.name ?? null, company, source_name, data_as_of, summary, attachment: null })

const manual = (
  id: string,
  at: string,
  project: { id: string; name: string } | null,
  company: string,
  source_name: string,
  data_as_of: string,
  summary: string,
  attachment: string,
): RetrievalRecord => ({ id, at, kind: 'manual', project_id: project?.id ?? null, project_name: project?.name ?? null, company, source_name, data_as_of, summary, attachment })

export const RECORDS: RetrievalRecord[] = [
  auto('rc-01', tz('2026-12-04T09:20:00'), PROJECTS.a41c, '上海昶垣照明工程有限公司', '本单位历史中标记录', '2026-12-01',
    '该企业近两年在本单位中标 3 次，均为景观照明养护类项目，其中一次与上海澜奕电气设备有限公司同场投标。'),
  auto('rc-02', tz('2026-12-04T09:21:00'), PROJECTS.a41c, '上海澜奕电气设备有限公司', '本单位历史中标记录', '2026-12-01',
    '该企业近两年在本单位中标 1 次；与上海昶垣照明工程有限公司同场投标 2 次，均未中标。'),
  manual('rc-03', tz('2026-12-04T14:05:00'), PROJECTS.a41c, '上海昶垣照明工程有限公司', '国家企业信用信息公示系统', '2026-12-03',
    '股东 2 人，高管 3 人，近三年无行政处罚记录。', '企业登记信息查询结果-20261204.pdf'),
  manual('rc-04', tz('2026-12-04T14:38:00'), PROJECTS.a41c, '上海澜奕电气设备有限公司', '国家企业信用信息公示系统', '2026-12-03',
    '股东 3 人，其中一名监事与昶垣照明的财务负责人同名；法定代表人另在 1 家企业任职。', '企业登记信息查询结果-20261204.pdf'),
  auto('rc-05', tz('2026-12-05T10:12:00'), PROJECTS.b7e2, '上海笃行信息科技有限公司', '已导入的企业登记信息快照', '2026-11-28',
    '注册资本 800 万元，股东 2 人为夫妻关系；与上海珂玥数码科技有限公司无工商登记交叉。'),
  auto('rc-06', tz('2026-12-05T10:12:00'), PROJECTS.b7e2, '上海珂玥数码科技有限公司', '已导入的企业登记信息快照', '2026-11-28',
    '注册资本 500 万元，法定代表人相同的企业 1 家，无经营异常记录。'),
  manual('rc-07', tz('2026-12-06T15:40:00'), PROJECTS.f28c, '上海泮塘保安服务有限公司', '中国执行信息公开网', '2026-12-05',
    '无被执行记录，无失信被执行人与限制消费信息。', '执行信息查询结果-20261206.pdf'),
  manual('rc-08', tz('2026-12-06T16:02:00'), PROJECTS.d40b, '上海芃骏市政设施养护有限公司', '全国建筑市场监管公共服务平台', '2026-12-05',
    '市政公用工程施工总承包三级资质，注册建造师 4 人；与上海珩屿光电科技有限公司无重复注册的建造师。', '资质与注册人员查询结果-20261206.pdf'),
  auto('rc-09', tz('2026-12-07T09:30:00'), PROJECTS.e5f7, '上海珩屿光电科技有限公司', '本单位投标人准入库', '2026-12-06',
    '2025 年 3 月准入，准入资料齐全；同一法定代表人另登记有上海橦桦物业管理有限公司。'),
]

export const RETRIEVAL_PLATFORM: RetrievalPlatform = {
  network_enabled: true,
  sources: SOURCES,
  records: RECORDS,
}
