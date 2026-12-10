/**
 * 风险等级与九类特征的展示表。全站只在这里给等级配颜色、给特征配名称。
 */
import { GRADES } from '@/lib/types/analysis'
import type { CategoryKey, IndustryKey, ProjectStatus, ReviewVerdictValue, RiskGrade, TenderCategoryKey, TenderGrade } from '@/lib/types/analysis'

export { GRADES }
export type { CategoryKey, RiskGrade, TenderCategoryKey, TenderGrade } from '@/lib/types/analysis'

type Tone = 'high' | 'suspect' | 'watch' | 'ok' | 'pending'

/** 每个等级一句话说明它凭什么成立 */
export const GRADE_INFO: Record<RiskGrade, { tone: Tone; brief: string }> = {
  重点核查: { tone: 'high', brief: '关联关系与行为证据较充分' },
  疑似异常: { tone: 'suspect', brief: '多项异常特征并存' },
  一般关注: { tone: 'watch', brief: '存在个别异常特征' },
  暂无法评级: { tone: 'pending', brief: '投标文件不全，无法比对' },
  未发现异常: { tone: 'ok', brief: '九类特征里已分析的都没有命中' },
}

export const TENDER_GRADE_TONE: Record<TenderGrade, Tone> = {
  重点关注: 'high',
  疑似风险: 'suspect',
  未发现异常: 'ok',
}

/** 等级的语气色：标中五档与标前三档（重点关注、疑似风险、未发现异常）都认 */
export const gradeTone = (grade: string | null | undefined): Tone => {
  if (!grade) return 'pending'
  if (grade in TENDER_GRADE_TONE) return TENDER_GRADE_TONE[grade as TenderGrade]
  return grade in GRADE_INFO ? GRADE_INFO[grade as RiskGrade].tone : 'pending'
}

/** 由重到轻的序号，用来排序；重点核查与重点关注同重；没有等级的排最后 */
const GRADE_ORDER_ALL: readonly string[] = ['重点核查', '重点关注', '疑似异常', '疑似风险', '一般关注', '暂无法评级', '未发现异常']
export const gradeRank = (grade: string | null | undefined): number => {
  const index = grade ? GRADE_ORDER_ALL.indexOf(grade) : -1
  return index === -1 ? GRADE_ORDER_ALL.length : index
}

/** 线索等级对应的线宽档位 */
export const gradeWeight = (grade: RiskGrade): number =>
  grade === '重点核查' ? 3 : grade === '疑似异常' ? 2 : grade === '一般关注' ? 1 : 0

/* ---------------------------------- 九类特征 ---------------------------------- */

export interface CategoryMeta {
  key: CategoryKey
  name: string
  /** 这一类在看什么 */
  about: string
  /** 分主体关联还是行为 */
  kind: 'subject' | 'behavior'
}

/** 九类特征，按编号顺序。名称全站统一，规则库、总览、分析页都从这里取。 */
export const CATEGORIES: readonly CategoryMeta[] = [
  { key: 'B1', name: '同人编制', about: '文档属性、制作机器、上传地址指向同一个人或同一台电脑', kind: 'behavior' },
  { key: 'B2', name: '联系人一致', about: '不同投标人的项目成员或联系方式相同', kind: 'subject' },
  { key: 'B3', name: '文件异常一致', about: '自主章节的文字、图片高度相似', kind: 'behavior' },
  { key: 'B4', name: '文件相互混装', about: '一家投标文件里出现另一家的名称或内容', kind: 'behavior' },
  { key: 'B10', name: '保证金同源', about: '投标保证金从同一账户转出', kind: 'behavior' },
  { key: 'B6', name: '股东关联', about: '不同投标人的股东、高管交叉', kind: 'subject' },
  { key: 'B5', name: '评标打分异常', about: '专家打分偏离或合计不一致', kind: 'behavior' },
  { key: 'B7', name: '约定特定中标', about: '事先约定中标对象，报价与响应与之对应', kind: 'behavior' },
  { key: 'B8', name: '陪标', about: '同一组合跨项目反复出现并伴随异常报价', kind: 'behavior' },
]

export const CATEGORY_NAME: Record<CategoryKey, string> = Object.fromEntries(
  CATEGORIES.map((item) => [item.key, item.name]),
) as Record<CategoryKey, string>

export const categoryMeta = (key: CategoryKey): CategoryMeta =>
  CATEGORIES.find((item) => item.key === key) ?? CATEGORIES[0]!

/** 一个规则类别的显示名：标中的九类与标前的七个类别都认；都不在就原样返回 */
export const categoryLabel = (key: string): string =>
  key in CATEGORY_NAME ? CATEGORY_NAME[key as CategoryKey] : (TENDER_CATEGORIES.find((item) => item.key === key)?.name ?? key)

/** 招标文件体检的七类情形 */
export const TENDER_CATEGORIES: ReadonlyArray<{ key: TenderCategoryKey; name: string }> = [
  { key: 'A1', name: '设置市场壁垒' },
  { key: 'A2', name: '限定行业与业绩范围' },
  { key: 'A3', name: '设置规模与财务门槛' },
  { key: 'A4', name: '限定所有制与组织形式' },
  { key: 'A5', name: '指定品牌与特定产品' },
  { key: 'A6', name: '评分标准设置不当' },
  { key: 'A7', name: '其他排斥与限制' },
]

/* ---------------------------------- 行业与状态 ---------------------------------- */

export const INDUSTRIES: ReadonlyArray<{ key: IndustryKey; name: string; short: string }> = [
  { key: 'lighting', name: '照明设施养护', short: '照明养护' },
  { key: 'it_equipment', name: '信息技术设备', short: '信息技术设备' },
  { key: 'property_service', name: '物业服务', short: '物业服务' },
  { key: 'repair_works', name: '工程修缮', short: '工程修缮' },
]

/** 早期数据里的行业键与现在的写法不一致，按键取名称时一并认 */
const INDUSTRY_ALIAS: Record<string, IndustryKey> = { it: 'it_equipment', property: 'property_service', construction: 'repair_works' }

/** 行业的展示名：优先用接口给出的名称，没有时按键取；都不是就按“通用” */
export const industryName = (key: IndustryKey | string | null | undefined, name?: string | null): string =>
  name || INDUSTRIES.find((item) => item.key === key || item.key === INDUSTRY_ALIAS[key ?? ''])?.name || '通用'

export const PROJECT_STATUS: Record<ProjectStatus, string> = {
  preparing: '准备材料',
  running: '分析中',
  reviewing: '待复核',
  missing_data: '待补数据',
  done: '已完成',
}

export const REVIEW_LABEL: Record<ReviewVerdictValue, string> = {
  pending: '待复核',
  confirmed: '已确认',
  excluded: '已排除',
  to_verify: '待核',
}

/** 复核可选的三个结论 */
export const REVIEW_OPTIONS: ReadonlyArray<{ value: 'confirmed' | 'excluded' | 'to_verify'; label: string; hint: string }> = [
  { value: 'confirmed', label: '确认', hint: '证据成立，写进风险分析报告' },
  { value: 'excluded', label: '排除', hint: '有合理解释，不计入结论' },
  { value: 'to_verify', label: '待核', hint: '证据还不够，按“下一步核实什么”去补' },
]
