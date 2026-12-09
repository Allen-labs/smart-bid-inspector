/**
 * 项目一：照明设施养护。明确围标的情形，重点核查，待复核。
 * 昶垣照明与澜奕电气由同一人、同一台电脑制作，保证金同源，人员与联系方式相同；
 * 珩屿光电与芃骏养护技术方案雷同，但没有主体关联，定为疑似异常。
 */
import { tz } from './catalog'
import { EvidenceBuilder, clue, group, link, material, mb, statutoryClue, type DocRef } from './helpers'
import type { RelationGraph } from '@/lib/types/analysis'
import type { ProjectFixture } from './types'
import { TENDER_CHECKS } from './tenderChecks'

const doc = (id: string, file_name: string, bidder?: { id: string; name: string }): DocRef => ({
  id,
  file_name,
  bidder_id: bidder?.id ?? null,
  bidder_name: bidder?.name ?? null,
})

const a = { id: 'bd-7c1e-a1', name: '上海昶垣照明工程有限公司' }
const b = { id: 'bd-7c1e-a2', name: '上海澜奕电气设备有限公司' }
const c = { id: 'bd-7c1e-a3', name: '上海珩屿光电科技有限公司' }
const d = { id: 'bd-7c1e-a4', name: '上海芃骏市政设施养护有限公司' }
const e = { id: 'bd-7c1e-a5', name: '上海昱枞能源科技有限公司' }

const TENDER = doc('dc-7c1e-01', '2026年度园区路灯及景观照明养护工程招标文件.pdf')
const A_BIZ = doc('dc-7c1e-02', '上海昶垣照明工程有限公司-投标文件（商务标）.pdf', a)
const A_TECH = doc('dc-7c1e-03', '上海昶垣照明工程有限公司-投标文件（技术标）.docx', a)
const B_BIZ = doc('dc-7c1e-04', '上海澜奕电气设备有限公司-投标文件（商务标）.pdf', b)
const B_TECH = doc('dc-7c1e-05', '上海澜奕电气设备有限公司-投标文件（技术标）.docx', b)
const C_BID = doc('dc-7c1e-06', '上海珩屿光电科技有限公司-投标文件.pdf', c)
const D_BID = doc('dc-7c1e-07', '上海芃骏市政设施养护有限公司-投标文件.pdf', d)
const E_BID = doc('dc-7c1e-08', '上海昱枞能源科技有限公司-投标文件.pdf', e)
const PLATFORM = doc('dc-7c1e-09', '开标记录导出表.xlsx')

const platform = {
  columns: ['序号', '投标人', '投标报价（元）', '保证金转出账户', '制作机器码', '加密锁号', '上传地址', '上传时间'],
  rows: [
    ['1', a.name, '8,642,000.00', '招商银行上海曹杨支行 1219 0837 4415 206', '7F3A-9C21-B8E4-05D6', 'SH20261108372165', '101.80.36.117', '2026-12-03 09:41:07'],
    ['2', b.name, '8,715,600.00', '招商银行上海曹杨支行 1219 0837 4415 206', '7F3A-9C21-B8E4-05D6', 'SH20261108372165', '101.80.36.117', '2026-12-03 09:44:52'],
    ['3', c.name, '8,538,300.00', '中国银行上海张江支行 1045 6371 0092 184', 'C2D8-4E7A-91B0-33FC', 'SH20261027661008', '114.92.21.66', '2026-12-03 10:02:31'],
    ['4', d.name, '8,601,750.00', '建设银行上海川沙支行 3105 0122 8830 007', '5B91-E0D3-72A8-C644', 'SH20261110903372', '114.92.21.66', '2026-12-03 10:15:48'],
    ['5', e.name, '8,486,500.00', '工商银行上海金桥支行 9821 3300 0774 156', 'E8C4-1A9F-6D02-B753', 'SH20261122581194', '222.64.19.90', '2026-12-03 11:20:05'],
  ],
}

const ev = new EvidenceBuilder()

/* ---------------- 关联组一：昶垣照明 与 澜奕电气 ---------------- */

const A_PROPS: Array<[string, string]> = [
  ['文件名', A_TECH.file_name],
  ['作者', 'hys_zbs2024'],
  ['公司', '上海筠迈商务咨询有限公司'],
  ['创建时间', '2026-12-02 21:47:12'],
  ['最后保存者', 'hys_zbs2024'],
  ['修改时间', '2026-12-02 23:58:40'],
  ['编辑时间', '186 分钟'],
  ['应用程序', 'Microsoft Office Word'],
  ['修订次数', '74'],
]
const B_PROPS: Array<[string, string]> = [
  ['文件名', B_TECH.file_name],
  ['作者', 'hys_zbs2024'],
  ['公司', '上海筠迈商务咨询有限公司'],
  ['创建时间', '2026-12-02 21:51:36'],
  ['最后保存者', 'hys_zbs2024'],
  ['修改时间', '2026-12-03 00:26:03'],
  ['编辑时间', '164 分钟'],
  ['应用程序', 'Microsoft Office Word'],
  ['修订次数', '61'],
]

const c1 = statutoryClue({
  rule_id: 'B1-06',
  category: 'B1',
  title: '两家投标文件由同一台电脑、同一把加密锁制作',
  evidence: [
    ev.platform(PLATFORM, platform, '开标记录第 1 行', `昶垣照明：制作机器码 7F3A-9C21-B8E4-05D6，加密锁号 SH20261108372165`, [[0, 4], [0, 5]]),
    ev.platform(PLATFORM, platform, '开标记录第 2 行', `澜奕电气：制作机器码 7F3A-9C21-B8E4-05D6，加密锁号 SH20261108372165`, [[1, 4], [1, 5]]),
  ],
  fact: '开标记录显示，昶垣照明与澜奕电气的投标文件制作机器码同为 7F3A-9C21-B8E4-05D6，加密锁号同为 SH20261108372165。',
  inference: '加密锁一家投标人一把，制作机器码对应一台电脑。两者同时相同，说明两份投标文件是在同一台电脑上用同一把锁生成的，属于法定视为串通投标的情形。除非两家能说明是平台制作软件出错或委托了同一家代办机构。',
  next_step: '向交易平台调取这把加密锁的办理与领用记录，核对领用人；请两家投标人当场说明投标文件由谁、在哪台电脑上制作。',
  model: { opinion: '支持', reason: '两家的制作机器码与加密锁号完全一致，上传时间只相隔 4 分钟。没有见到平台默认值或代办机构的说明，属于法定情形。' },
})

const c2 = statutoryClue({
  rule_id: 'B1-03',
  category: 'B1',
  title: '两份技术标的创建时间只差 4 分钟',
  evidence: [ev.meta(A_TECH, A_PROPS, ['创建时间']), ev.meta(B_TECH, B_PROPS, ['创建时间'])],
  fact: '两份技术标的文档创建时间分别是 2026-12-02 21:47:12 和 21:51:36，相差 4 分 24 秒，都落在晚上 9 点 47 分之后的 5 分钟里。',
  inference: '两家各自独立编制的投标文件，创建时间恰好落在同一个 5 分钟里，可能性很低。更可能是一人在同一台电脑上先后另存了两份文件。',
  next_step: '调取两家投标人 12 月 2 日晚间的办公场所出入记录，核对当时谁在操作电脑。',
  model: { opinion: '支持', reason: '创建时间相差不到 5 分钟，且与同一把加密锁制作相互印证。' },
})

const c3 = statutoryClue({
  rule_id: 'B1-01',
  category: 'B1',
  title: '两份技术标的文档作者与最后保存者是同一个账号',
  evidence: [ev.meta(A_TECH, A_PROPS, ['作者', '最后保存者']), ev.meta(B_TECH, B_PROPS, ['作者', '最后保存者'])],
  fact: '两份技术标的作者和最后保存者都是 hys_zbs2024，不是软件的默认用户名。',
  inference: '同一个账号先后保存了两家投标人的文件，说明两份文件经过同一个人之手。',
  next_step: '请两家投标人各自提供编制人员名单与电脑资产编号，核对 hys_zbs2024 这个账号归属哪一方。',
  model: { opinion: '支持', reason: '作者与最后保存者一致且不是默认用户名，与创建时间重合、同一把加密锁制作相互印证。' },
})

const c4 = statutoryClue({
  rule_id: 'B1-02',
  category: 'B1',
  title: '两份文档的公司属性是同一家第三方公司',
  evidence: [ev.meta(A_TECH, A_PROPS, ['公司']), ev.meta(B_TECH, B_PROPS, ['公司'])],
  fact: '两份技术标的公司属性都是“上海筠迈商务咨询有限公司”，与两家投标人的名称都不符。',
  inference: '公司属性记录的是编辑文件时电脑所属的单位。两家投标人的文件里写的是同一家第三方公司，说明文件很可能是在这家公司的电脑上制作的。',
  next_step: '核对上海筠迈商务咨询有限公司的股东与业务往来，查清它同两家投标人是什么关系；请两家说明是否委托了同一家代理机构。',
  model: { opinion: '支持', reason: '公司属性指向同一家与投标人无关的公司，不是软件默认值。' },
})

const c5 = clue({
  rule_id: 'B1-07',
  category: 'B1',
  title: '两家投标文件从同一个地址上传',
  evidence: [
    ev.platform(PLATFORM, platform, '开标记录第 1 行', '昶垣照明：上传地址 101.80.36.117，上传时间 2026-12-03 09:41:07', [[0, 6], [0, 7]]),
    ev.platform(PLATFORM, platform, '开标记录第 2 行', '澜奕电气：上传地址 101.80.36.117，上传时间 2026-12-03 09:44:52', [[1, 6], [1, 7]]),
  ],
  rule_grade: '一般关注',
  fact: '两家投标文件的上传地址都是 101.80.36.117，上传时间分别是 09:41:07 和 09:44:52，相隔不到 4 分钟。',
  inference: '同一个地址可能是同一栋楼、同一条宽带，也可能用了同一个网络出口。单独看说明不了问题，与同一把加密锁制作放在一起看，指向两份文件在同一处上传。',
  next_step: '向交易平台核对上传地址的归属，再向运营商核实这个地址在 12 月 3 日上午登记在哪个单位。',
  model: { opinion: '存疑', reason: '同一个上传地址有合理解释（同一楼宇、同一网络出口），单独不足以定性，结合其他线索看待。' },
})

const c6 = clue({
  rule_id: 'B2-02',
  category: 'B2',
  title: '两家投标文件的项目负责人是同一个人',
  evidence: [
    ev.text(A_BIZ, 31, '拟任本工程项目负责人：厉望舒，二级建造师（市政公用工程），注册证书编号：沪231212345678，现为本单位职工，社会保险由本单位缴纳。', {
      heading: '拟派项目负责人简历',
      before: ['姓名：厉望舒　　性别：男　　年龄：41　　学历：本科'],
      after: ['类似业绩：2024年度金桥出口加工区道路照明养护工程（项目负责人）。'],
    }),
    ev.text(B_BIZ, 29, '拟任本工程项目负责人：厉望舒，二级建造师（市政公用工程），注册证书编号：沪231212345678，现为本单位职工，社会保险由本单位缴纳。', {
      heading: '拟派项目负责人简历',
      before: ['姓名：厉望舒　　性别：男　　年龄：41　　学历：本科'],
      after: ['类似业绩：2023年度川沙新镇路灯设施维护工程（项目负责人）。'],
    }),
  ],
  weight: 'strong',
  fact: '两家投标文件的项目负责人都是厉望舒，注册证书编号相同，社保缴纳单位都写的是昶垣照明。',
  inference: '同一个人不能同时是两家投标人的项目负责人。要么澜奕电气借用了昶垣的人员，要么两家由同一批人操办。',
  next_step: '核对厉望舒的劳动合同与社保缴费记录，确认他与澜奕电气有没有劳动关系。',
  model: { opinion: '支持', reason: '证书编号与社保单位都指向昶垣照明，澜奕电气使用同一人担任项目负责人没有合理解释。' },
})

const c7 = clue({
  rule_id: 'B2-03',
  category: 'B2',
  title: '两家授权委托书上的联系电话与邮箱相同',
  evidence: [
    ev.text(A_BIZ, 12, '代理人联系方式：手机 138 1734 0612，电子邮箱 lws@changyuan-sh.com，以公司名义参加 2026年度园区路灯及景观照明养护工程 的投标活动。', {
      heading: '授权委托书',
      before: ['本授权委托书声明：我 宦启铭 （姓名）系 上海昶垣照明工程有限公司 的法定代表人，现授权委托 厉望舒 （姓名）为我公司代理人，'],
      after: ['代理人在开标、评标、合同谈判过程中所签署的一切文件和处理与之有关的一切事务，我均予以承认。', '投标人：上海昶垣照明工程有限公司（盖章）　法定代表人：（签字）'],
    }),
    ev.text(B_BIZ, 11, '代理人联系方式：手机 138 1734 0612，电子邮箱 lws@changyuan-sh.com，以公司名义参加 2026年度园区路灯及景观照明养护工程 的投标活动。', {
      heading: '授权委托书',
      before: ['本授权委托书声明：我 融子昂 （姓名）系 上海澜奕电气设备有限公司 的法定代表人，现授权委托 劳观澜 （姓名）为我公司代理人，'],
      after: ['代理人在开标、评标、合同谈判过程中所签署的一切文件和处理与之有关的一切事务，我均予以承认。', '投标人：上海澜奕电气设备有限公司（盖章）　法定代表人：（签字）'],
    }),
  ],
  weight: 'strong',
  fact: '两家授权委托书上的手机号都是 138 1734 0612，电子邮箱都是 lws@changyuan-sh.com，后者的域名属于昶垣照明。',
  inference: '同一个手机号出现在两家投标人的授权委托书上，说明对外办投标事宜的是同一个联系人。澜奕电气的委托书里留着昶垣的邮箱域名，更像是照着昶垣的文件改的。',
  next_step: '按这个手机号向运营商查询实名登记人；请两家分别书面说明这个号码和邮箱由谁使用。',
  model: { opinion: '支持', reason: '手机号相同，且澜奕电气委托书里保留了昶垣照明的邮箱域名，难以用巧合解释。' },
})

const c8 = statutoryClue({
  rule_id: 'B10-01',
  category: 'B10',
  title: '两家的投标保证金从同一个账户转出',
  evidence: [
    ev.platform(PLATFORM, platform, '开标记录第 1 行', '昶垣照明：保证金转出账户 招商银行上海曹杨支行 1219 0837 4415 206', [[0, 3]]),
    ev.platform(PLATFORM, platform, '开标记录第 2 行', '澜奕电气：保证金转出账户 招商银行上海曹杨支行 1219 0837 4415 206', [[1, 3]]),
  ],
  fact: '两家投标人的保证金 17 万元，都是从招商银行上海曹杨支行 1219 0837 4415 206 这个账户转出的。',
  inference: '招标文件要求保证金从投标人基本账户转出。同一个账户给两家转保证金，是典型的保证金同源。',
  next_step: '调取该账户的开户信息与流水，确认户名，再核对它同两家投标人的关系。',
  model: { opinion: '支持', reason: '保证金从同一账户转出，属于法定情形。' },
})

const c9 = clue({
  rule_id: 'B4-01',
  category: 'B4',
  title: '澜奕电气的投标函落款写的是昶垣照明',
  evidence: [
    ev.text(B_BIZ, 6, '投标人：上海昶垣照明工程有限公司（盖章）', {
      heading: '投标函',
      before: ['1．我方已仔细研究了招标文件的全部内容，愿意以人民币 捌佰柒拾壹万伍仟陆佰元 （¥8,715,600.00）的投标报价，工期 365 日历天，按合同约定实施和完成本项目。'],
      after: ['法定代表人或其委托代理人：（签字）', '日期：2026 年 12 月 1 日'],
    }),
  ],
  weight: 'strong',
  fact: '澜奕电气投标函的落款单位写成了“上海昶垣照明工程有限公司”，盖的却是澜奕电气的电子印章。',
  inference: '这种错误通常是把别人的文件拿来改的时候没有改干净，说明澜奕电气的投标函是在昶垣照明的文件基础上改出来的。',
  next_step: '请澜奕电气书面说明投标函的编制过程；逐页核对两家投标文件里其余的落款与单位名称。',
  model: { opinion: '支持', reason: '落款单位与盖章单位不一致，且落款正是另一家投标人，文件相互混装成立。' },
})

const c10 = clue({
  rule_id: 'B3-01',
  category: 'B3',
  title: '两份技术标的养护方案有 9 段文字完全相同',
  evidence: [
    ev.text(A_TECH, 74, '夜班分三个时段：19:00 至 23:00 巡查主干道及交叉口，23:00 至 03:00 巡查支路与园区内围，03:00 至 05:30 复查当夜报修工单并完成闭环，交接班时在调度平台打卡并上传巡查照片。', {
      heading: '4.3 夜间巡查与排班',
      before: ['根据园区道路等级与故障发生时段，巡查按三班制安排，每个班次 2 人 1 车，巡查范围覆盖全部 63 条道路与 41 处景观照明节点。'],
      after: ['遇台风、暴雨等极端天气，启动应急巡查，重点排查易积水路段的配电箱与灯杆基础。'],
    }),
    ev.text(B_TECH, 69, '夜班分三个时段：19:00 至 23:00 巡查主干道及交叉口，23:00 至 03:00 巡查支路与园区内围，03:00 至 05:30 复查当夜报修工单并完成闭环，交接班时在调度平台打卡并上传巡查照片。', {
      heading: '4.2 巡查安排',
      before: ['巡查车辆加装定位与车载报修终端，巡查轨迹实时回传调度中心。'],
      after: ['应急抢修队伍 30 分钟内到达现场，一般故障当日修复。'],
    }),
  ],
  weight: 'strong',
  fact: '两家技术标的养护方案里有 9 段文字完全相同，最长一段 412 字。已排除照录招标文件的段落，这些内容在招标文件里找不到。',
  inference: '自主撰写的方案出现大段雷同，说明两份方案由同一个人编写，或者互相参照过。',
  next_step: '请两家分别提供方案的编写人员和初稿的修改记录，比对两份文档的修订时间线。',
  model: { opinion: '支持', reason: '雷同段落是自主撰写的巡查安排与人员排班，不是行业通用表述，也不在招标文件里。' },
})

const c11 = clue({
  rule_id: 'B3-04',
  category: 'B3',
  title: '两份技术标里有 6 张照片完全相同',
  evidence: [
    ev.text(A_TECH, 88, '图 4-3　备品库现场（常备 LED 模组 600 套、灯杆 12 根、电缆 1,200 米）', {
      heading: '4.7 项目部与仓库布置',
      before: ['本项目在园区东侧租赁办公及仓储用房一处，面积约 260 平方米，其中备品库 120 平方米。'],
      after: ['库房实行出入库登记，每月盘点一次，低于安全库存时自动补货。'],
    }),
    ev.text(B_TECH, 83, '图 4-3　备品库现场（常备 LED 模组 600 套、灯杆 12 根、电缆 1,200 米）', {
      heading: '4.6 备品备件库',
      before: ['为保障响应速度，本公司就近设立备品备件库。'],
      after: ['备品备件按灯具型号分类存放，台账每周更新。'],
    }),
  ],
  rule_grade: '疑似异常',
  weight: 'weak',
  fact: '两家技术标里有 6 张照片完全相同，包括 1 张项目部办公室和 5 张仓库照片，图注也一字不差。',
  inference: '照片相同说明两家共用了素材。单独看可能只是资料共享；结合同一台电脑制作来看，这些照片是在同一处拍的。',
  next_step: '读取这 6 张照片的拍摄时间与设备信息，核对拍摄地点。',
  model: { opinion: '存疑', reason: '照片相同也可能是共用素材，单独不足以定性，结合其他线索看待。' },
})

const g1 = group({
  id: 'g-7c1e-1',
  bidder_ids: [a.id, b.id],
  bidder_names: [a.name, b.name],
  grade: '重点核查',
  statutory: true,
  clues: [c1, c2, c3, c4, c5, c6, c7, c8, c9, c10, c11],
  hardest_text: '两家投标文件由同一把加密锁制作，创建时间只差 4 分钟',
  conclusion:
    '昶垣照明与澜奕电气的投标文件由同一台电脑、同一把加密锁制作，创建时间只差 4 分钟，保证金从同一账户转出，项目负责人和联系电话相同。五类特征互相印证，命中法定视为串通投标的情形。',
})

/* ---------------- 关联组二：珩屿光电 与 芃骏养护 ---------------- */

const g2c1 = clue({
  rule_id: 'B3-01',
  category: 'B3',
  title: '两家的灯具清洗作业流程有 7 段雷同',
  evidence: [
    ev.text(C_BID, 83, '清洗作业分四步：先断电并验电，再用中性清洗剂浸泡灯罩 10 分钟，然后用软毛刷逐片刷洗，最后用去离子水冲洗并自然晾干 30 分钟后通电测试。', {
      heading: '5.2 灯具清洗作业流程',
      before: ['景观照明灯具每季度清洗一次，路灯灯具每半年清洗一次。'],
      after: ['清洗废水集中回收，不在绿地内直接排放。'],
    }),
    ev.text(D_BID, 121, '清洗作业分四步：先断电并验电，再用中性清洗剂浸泡灯罩 10 分钟，然后用软毛刷逐片刷洗，最后用去离子水冲洗并自然晾干 30 分钟后通电测试。', {
      heading: '第五章 作业流程',
      before: ['灯具外壳积尘会使光衰加快，定期清洗可以维持照度。'],
      after: ['作业人员须持低压电工证上岗。'],
    }),
  ],
  grade: '疑似异常',
  weight: 'strong',
  fact: '两家投标文件的作业流程有 7 段雷同，最长一段 238 字。招标文件里没有这些段落，它们是自主撰写的。',
  inference: '雷同的段落集中在作业流程的通用步骤，与评分办法里的评分点逐条对应。两家可能各自按评分点撰写，也可能参照了同一份底稿。',
  next_step: '调取两家投标文件的修订记录，看这些段落在各自文档里是什么时候写入的。',
  model: { opinion: '存疑', reason: '雷同段落是按评分点逐条写的作业步骤，存在各自按同一份评分办法撰写的合理可能。强规则命中、模型存疑，降一级为疑似异常。' },
})

const g2c2 = clue({
  rule_id: 'B1-07',
  category: 'B1',
  title: '两家投标文件从同一个地址上传',
  evidence: [
    ev.platform(PLATFORM, platform, '开标记录第 3 行', '珩屿光电：上传地址 114.92.21.66，上传时间 2026-12-03 10:02:31', [[2, 6], [2, 7]]),
    ev.platform(PLATFORM, platform, '开标记录第 4 行', '芃骏养护：上传地址 114.92.21.66，上传时间 2026-12-03 10:15:48', [[3, 6], [3, 7]]),
  ],
  rule_grade: '一般关注',
  fact: '两家投标文件的上传地址都是 114.92.21.66，上传时间相隔 13 分钟。制作机器码与加密锁号各不相同。',
  inference: '同一个上传地址、不同的制作电脑，可能是同一栋楼里的两家公司，也可能是同一个网络出口。单独不足以说明问题。',
  next_step: '向运营商核实这个地址登记在哪个单位；如果是一栋写字楼，核对两家是否在同一楼层办公。',
  model: { opinion: '存疑', reason: '上传地址相同但制作机器与加密锁不同，存在同一楼宇、同一网络出口的合理解释。' },
})

const g2c3 = clue({
  rule_id: 'B3-06',
  category: 'B3',
  title: '两家报价之差恰好是 3 个月的电费包干价',
  evidence: [
    ev.platform(PLATFORM, platform, '开标记录第 3 行', '珩屿光电：投标报价 8,538,300.00 元', [[2, 2]]),
    ev.platform(PLATFORM, platform, '开标记录第 4 行', '芃骏养护：投标报价 8,601,750.00 元', [[3, 2]]),
  ],
  rule_grade: '疑似异常',
  weight: 'weak',
  fact: '两家报价分别是 8,538,300 元和 8,601,750 元，相差 63,450 元，恰好等于招标文件里 3 个月的照明电费包干价（每月 21,150 元）。',
  inference: '按同一张成本测算表、只在电费一项上做增减，会得出这种规律性的差价。也可能是巧合。',
  next_step: '调取两家投标报价的成本测算表，比对人工、材料、电费三项的单价取值。',
  model: { opinion: '存疑', reason: '报价差与电费包干价成整数倍关系，有按同一成本表报价的可能，但单凭这一个数字不能定性。' },
})

const g2c4 = clue({
  rule_id: 'B3-04',
  category: 'B3',
  title: '两家的灯具图片有 3 张相同',
  evidence: [
    ev.text(C_BID, 96, '图 5-6　120W 模组化 LED 路灯（产品图册）', {
      heading: '5.5 主要灯具图片',
      before: ['本项目拟投入的灯具均为一线品牌的成熟产品。'],
      after: ['以上图片引自厂家产品手册。'],
    }),
    ev.text(D_BID, 134, '图 5-6　120W 模组化 LED 路灯（产品图册）', {
      heading: '5.4 拟投入灯具',
      after: ['灯具质保 5 年。'],
    }),
  ],
  rule_grade: '一般关注',
  weight: 'weak',
  fact: '两家投标文件里有 3 张灯具图片相同，图注都注明引自产品图册。',
  inference: '图片是灯具厂商公开的产品图，任何投标人都能拿到。相同的图片说明两家选了同一款灯具，不构成围标的证据。',
  next_step: '不必单独核实。如果这一组其余线索坐实，再核对这些图片的来源文件。',
  model: { opinion: '存疑', reason: '图片为厂商公开的产品图，属于公共素材，单独不构成围标线索，降为一般关注。' },
})

const g2 = group({
  id: 'g-7c1e-2',
  bidder_ids: [c.id, d.id],
  bidder_names: [c.name, d.name],
  grade: '疑似异常',
  statutory: false,
  clues: [g2c1, g2c2, g2c3, g2c4],
  conclusion:
    '珩屿光电与芃骏养护的作业流程有 7 段雷同，上传地址相同，报价差与电费包干价成整数倍关系。三类异常并存，但没有人员、账户上的主体关联，制作电脑也各不相同，定为疑似异常。',
})

/* ---------------- 关系图谱 ---------------- */

const N_MANAGER = 'n-manager'
const N_AUTHOR = 'n-author'
const N_PHONE = 'n-phone'
const N_DEPOSIT = 'n-deposit'
const N_PRICE = 'n-price'

const graph: RelationGraph = {
  nodes: [
    { id: a.id, kind: 'bidder', label: a.name, bidder_id: a.id, grade: '重点核查', sub: '报价 864.20 万元' },
    { id: b.id, kind: 'bidder', label: b.name, bidder_id: b.id, grade: '重点核查', sub: '报价 871.56 万元' },
    { id: c.id, kind: 'bidder', label: c.name, bidder_id: c.id, grade: '疑似异常', sub: '报价 853.83 万元' },
    { id: d.id, kind: 'bidder', label: d.name, bidder_id: d.id, grade: '疑似异常', sub: '报价 860.18 万元' },
    { id: e.id, kind: 'bidder', label: e.name, bidder_id: e.id, grade: null, sub: '报价 848.65 万元' },
    { id: N_MANAGER, kind: 'person', label: '厉望舒', sub: '两家的项目负责人' },
    { id: N_AUTHOR, kind: 'person', label: 'hys_zbs2024', sub: '两份文件的作者' },
    { id: N_PHONE, kind: 'person', label: '138 1734 0612', sub: '委托书的手机号' },
    { id: N_DEPOSIT, kind: 'price', label: '账户 4415 206', sub: '两家保证金的转出账户' },
    { id: N_PRICE, kind: 'price', label: '相差 63,450 元', sub: '恰为 3 个月电费包干价' },
  ],
  edges: [
    link(a.id, b.id, 'B1', [c1, c2, c4, c5]),
    link(a.id, b.id, 'B4', [c9]),
    link(a.id, b.id, 'B3', [c10, c11]),
    link(a.id, N_AUTHOR, 'B1', [c3]),
    link(b.id, N_AUTHOR, 'B1', [c3]),
    link(a.id, N_MANAGER, 'B2', [c6]),
    link(b.id, N_MANAGER, 'B2', [c6]),
    link(a.id, N_PHONE, 'B2', [c7]),
    link(b.id, N_PHONE, 'B2', [c7]),
    link(a.id, N_DEPOSIT, 'B10', [c8]),
    link(b.id, N_DEPOSIT, 'B10', [c8]),
    link(c.id, d.id, 'B3', [g2c1, g2c4]),
    link(c.id, d.id, 'B1', [g2c2]),
    link(c.id, N_PRICE, 'B3', [g2c3]),
    link(d.id, N_PRICE, 'B3', [g2c3]),
  ],
}

const startedAt = [tz('2026-12-07T15:42:18'), tz('2026-12-03T14:10:05')]

export const p1: ProjectFixture = {
  bidders: [a, b, c, d, e],
  card: {
    id: 'a41c0f7e9b21',
    name: '2026年度园区路灯及景观照明养护工程',
    industry: 'lighting',
    procurement_mode: '公开招标',
    group: '园区设施管理组',
    owner: '竺文岚',
    bidder_count: 5,
    document_count: 10,
    status: 'reviewing',
    grade: '重点核查',
    group_count: 2,
    clue_count: 15,
    analysis_count: 2,
    last_analysis_at: startedAt[0]!,
    created_at: tz('2026-11-16T10:05:31'),
    pack: 'lighting',
    reviewed_group_count: 0,
    can_review: true,
  },
  documents: [TENDER, A_BIZ, A_TECH, B_BIZ, B_TECH, C_BID, D_BID, E_BID, PLATFORM, doc('dc-7c1e-10', '评标委员会评分汇总表.xlsx')],
  materials: [
    material({ id: TENDER.id, role: 'tender', title: '招标文件', file_name: TENDER.file_name, bidder_id: null, bidder_name: null, page_count: 86, size: mb(3.8) }, tz('2026-11-17T09:12:40')),
    material({ id: A_BIZ.id, role: 'bid', title: '投标文件（商务标）', file_name: A_BIZ.file_name, bidder_id: a.id, bidder_name: a.name, page_count: 62, size: mb(5.2) }, tz('2026-12-03T13:20:11')),
    material({ id: A_TECH.id, role: 'bid', title: '投标文件（技术标）', file_name: A_TECH.file_name, bidder_id: a.id, bidder_name: a.name, page_count: 106, size: mb(14.6) }, tz('2026-12-03T13:21:02')),
    material({ id: B_BIZ.id, role: 'bid', title: '投标文件（商务标）', file_name: B_BIZ.file_name, bidder_id: b.id, bidder_name: b.name, page_count: 58, size: mb(4.7) }, tz('2026-12-03T13:24:36')),
    material({ id: B_TECH.id, role: 'bid', title: '投标文件（技术标）', file_name: B_TECH.file_name, bidder_id: b.id, bidder_name: b.name, page_count: 96, size: mb(12.9) }, tz('2026-12-03T13:25:19')),
    material({ id: C_BID.id, role: 'bid', title: '投标文件', file_name: C_BID.file_name, bidder_id: c.id, bidder_name: c.name, page_count: 141, size: mb(18.3) }, tz('2026-12-03T13:31:48')),
    material({ id: D_BID.id, role: 'bid', title: '投标文件', file_name: D_BID.file_name, bidder_id: d.id, bidder_name: d.name, page_count: 189, size: mb(22.4) }, tz('2026-12-03T13:36:20')),
    material({ id: E_BID.id, role: 'bid', title: '投标文件', file_name: E_BID.file_name, bidder_id: e.id, bidder_name: e.name, page_count: 132, size: mb(16.1) }, tz('2026-12-03T13:39:54')),
    material({ id: PLATFORM.id, role: 'platform', title: '开标记录导出表', file_name: PLATFORM.file_name, bidder_id: null, bidder_name: null, page_count: 1, size: 18_430 }, tz('2026-12-03T13:05:27')),
    material({ id: 'dc-7c1e-10', role: 'evaluation', title: '评标委员会评分汇总表', file_name: '评标委员会评分汇总表.xlsx', bidder_id: null, bidder_name: null, page_count: 3, size: 42_180 }, tz('2026-12-07T09:48:33')),
  ],
  platform,
  missingKeys: ['registry', 'history'],
  analysis: {
    started_at: startedAt[0]!,
    finished_at: tz('2026-12-07T15:44:02'),
    grade: '重点核查',
    conclusion:
      '重点核查。最充分的一组是昶垣照明与澜奕电气：两份投标文件由同一台电脑、同一把加密锁制作，创建时间只差 4 分钟，另有人员、联系方式、保证金共 11 条线索，命中法定情形。',
    groups: [g1, g2],
    graph,
    timeline: [
      { id: 't1', kind: 'hypothesis', text: '昶垣照明与澜奕电气的投标文件由同一个人制作', evidence_ids: ['E-01', 'E-02'] },
      { id: 't2', kind: 'evidence', text: '制作机器码、加密锁号、创建时间、文档作者、公司属性五项一致，保证金从同一账户转出', evidence_ids: ['E-01', 'E-02', 'E-03', 'E-04', 'E-05', 'E-06', 'E-07', 'E-08', 'E-15', 'E-16'] },
      { id: 't3', kind: 'conclusion', text: '昶垣照明与澜奕电气：重点核查，命中法定情形', evidence_ids: [] },
      { id: 't4', kind: 'hypothesis', text: '珩屿光电与芃骏养护的技术方案出自同一份底稿', evidence_ids: ['E-22', 'E-23'] },
      { id: 't5', kind: 'evidence', text: '作业流程 7 段雷同，上传地址相同，报价差恰为 3 个月电费；灯具图片是厂商图册，分量很轻', evidence_ids: ['E-22', 'E-23', 'E-24', 'E-25', 'E-26', 'E-27'] },
      { id: 't6', kind: 'conclusion', text: '珩屿光电与芃骏养护：疑似异常，没有主体关联', evidence_ids: [] },
      { id: 't7', kind: 'missing', text: '还缺两家的企业股东数据和历史项目记录，股东关联、约定特定中标、陪标三类没有分析', evidence_ids: [] },
    ],
    excluded_count: 8,
    excluded_notes: [
      '五家投标文件末尾的《安全生产承诺书》共 5 段文字相同，是照录招标文件第八章的格式文本，不计入。',
      '另有 3 处段落在招标文件里能逐字找到，已按“照录招标文件”排除。',
    ],
    judgement: { supported: 9, overruled: 0, doubtful: 6 },
  },
  runStartedAt: startedAt,
  tenderCheck: TENDER_CHECKS.a41c0f7e9b21!,
}
