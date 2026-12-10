/**
 * 特征点：按需求清单的说法组织规则类别。标前七项、标中八项。
 * 分析页的特征命中、总览的特征分布、报告里的归类都从这里取名，全站一个说法。
 *
 * 标前的七项与招标文件规则的七个类别一一对应；
 * 标中的八项对应投标文件规则的九个类别，其中“投标人关联关系”包含股东关联与保证金同源两类。
 */
import type { CategoryKey, TenderCategoryKey } from '@/lib/types/analysis'

export type AnalysisStage = 'pre' | 'mid'

export interface StageMeta {
  key: AnalysisStage
  /** 标前 / 标中 */
  short: string
  /** 这一阶段分析什么 */
  name: string
  /** 核心问题 */
  question: string
}

export const STAGES: readonly StageMeta[] = [
  { key: 'pre', short: '标前', name: '采购文件排他性', question: '采购条件是否公平、合理，是否存在隐性排他和不合理限制' },
  { key: 'mid', short: '标中', name: '投标文件围标串标', question: '多家投标人之间是否存在异常关联、协同行为或陪标特征' },
] as const

export const stageMeta = (stage: AnalysisStage): StageMeta => STAGES.find((item) => item.key === stage) ?? STAGES[1]!

export interface Trait {
  key: string
  stage: AnalysisStage
  /** 特征点名称 */
  name: string
  /** 这一项在看什么 */
  about: string
  /** 对应的规则类别 */
  categories: Array<CategoryKey | TenderCategoryKey>
}

/** 标前七项特征 */
export const PRE_TRAITS: readonly Trait[] = [
  { key: 'P1', stage: 'pre', name: '设置市场壁垒', about: '直接或变相对外地企业进入本地市场设置阻碍', categories: ['A1'] },
  { key: 'P2', stage: 'pre', name: '限定行业范围', about: '限定投标人所在行业，或限制其他行业参与竞争', categories: ['A2'] },
  { key: 'P3', stage: 'pre', name: '排斥中小企业', about: '设置规模、财务、业绩等不合理限制', categories: ['A3'] },
  { key: 'P4', stage: 'pre', name: '限定企业形式', about: '非法限定投标人的所有制、组织形式', categories: ['A4'] },
  { key: 'P5', stage: 'pre', name: '指定特定对象', about: '指向、限定或指定特定投标人、特定产品', categories: ['A5'] },
  { key: 'P6', stage: 'pre', name: '无关评审标准', about: '设置与项目实施不必要或无关的评审标准', categories: ['A6'] },
  { key: 'P7', stage: 'pre', name: '其他不合理限制', about: '以其他不合理条件限制或排斥潜在投标人', categories: ['A7'] },
]

/** 标中八项特征 */
export const MID_TRAITS: readonly Trait[] = [
  { key: 'M1', stage: 'mid', name: '同人编制', about: '不同投标人的投标文件由同一单位或者个人编制', categories: ['B1'] },
  { key: 'M2', stage: 'mid', name: '联系人一致', about: '项目管理成员或联系人员为同一人', categories: ['B2'] },
  { key: 'M3', stage: 'mid', name: '文件异常一致', about: '投标文件异常一致，或报价呈规律性差异', categories: ['B3'] },
  { key: 'M4', stage: 'mid', name: '文件相互混装', about: '不同投标人的投标文件相互混装', categories: ['B4'] },
  { key: 'M5', stage: 'mid', name: '约定特定中标', about: '事先约定由某一特定投标人中标、成交', categories: ['B7'] },
  { key: 'M6', stage: 'mid', name: '陪标恶意串通', about: '同一组合跨项目反复出现，并伴随异常报价或无效响应', categories: ['B8'] },
  { key: 'M7', stage: 'mid', name: '专家与投标人串通', about: '专家打分异常偏离，或打分合计不一致', categories: ['B5'] },
  { key: 'M8', stage: 'mid', name: '投标人关联关系', about: '股东、高管、联系方式交叉，或保证金从同一账户转出', categories: ['B6', 'B10'] },
]

export const traitsOf = (stage: AnalysisStage): readonly Trait[] => (stage === 'pre' ? PRE_TRAITS : MID_TRAITS)

/** 一个规则类别属于哪一项特征 */
export function traitOfCategory(category: string, stage: AnalysisStage): Trait | null {
  return traitsOf(stage).find((trait) => (trait.categories as readonly string[]).includes(category)) ?? null
}

/** 规则类别的显示名：标中用九类特征的表，标前用招标文件规则的七个类别 */
export function categoryName(stage: AnalysisStage, category: string): string {
  if (stage === 'pre') {
    const tender = PRE_CATEGORY_NAME[category as TenderCategoryKey]
    return tender ?? category
  }
  return MID_CATEGORY_NAME[category as CategoryKey] ?? category
}

/** 招标文件规则的七个类别名，与规则包一致 */
export const PRE_CATEGORY_NAME: Record<TenderCategoryKey, string> = {
  A1: '设置市场壁垒',
  A2: '限定行业与业绩范围',
  A3: '设置规模与财务门槛',
  A4: '限定所有制与组织形式',
  A5: '指定品牌与特定产品',
  A6: '评分标准设置不当',
  A7: '其他排斥与限制',
}

/** 投标文件规则的九个类别名，与规则包一致（编号沿用规则包：B9 空缺，保证金同源是 B10） */
export const MID_CATEGORY_NAME: Record<CategoryKey, string> = {
  B1: '同人编制',
  B2: '联系人一致',
  B3: '文件异常一致',
  B4: '文件相互混装',
  B10: '保证金同源',
  B6: '股东关联',
  B5: '评标打分异常',
  B7: '约定特定中标',
  B8: '陪标',
}
