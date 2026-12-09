/**
 * 规则库的数据契约：九类特征与规则、行业包、阈值、命中统计、改动留痕。
 * 招标文件体检的规则也在规则库里，单独成组。
 */
import type { CategoryKey, IndustryKey, RiskGrade, RuleCategoryKey, TenderCategoryKey } from './analysis'

/** 一条规则要用到哪类材料 */
export type MaterialNeed = 'tender' | 'bid' | 'platform' | 'evaluation' | 'registry' | 'history'

export type PackKey = 'baseline' | IndustryKey

export interface RuleThreshold {
  key: string
  label: string
  value: number
  unit: string
  min: number
  max: number
  step: number
  /** 这个阈值调大调小分别意味着什么 */
  hint: string
}

export interface Rule {
  id: string
  /** 围标串标规则进九类分布；招标文件体检的规则单独成组 */
  group: 'mid' | 'pre'
  category: RuleCategoryKey
  name: string
  /** 判断逻辑，写给人看 */
  logic: string
  grade: RiskGrade | TenderGradeAlias
  strength: 'strong' | 'weak'
  /** 是否属于法定情形 */
  statutory: boolean
  basis: string[]
  needs: MaterialNeed[]
  thresholds: RuleThreshold[]
  /** 命中后交模型排除公共素材 */
  model_review: boolean
  enabled: boolean
  /** 近 90 天命中数 */
  hits_recent: number
  /** 被复核为误报的次数 */
  false_reports: number
  pack: PackKey
}

type TenderGradeAlias = '重点关注' | '疑似风险' | '未发现异常'

export interface RulePack {
  key: PackKey
  name: string
  description: string
  rule_count: number
  /** 有多少个项目按它分析 */
  applied_to: number
  version: string
  updated_at: string
}

export interface CategoryStat {
  key: RuleCategoryKey
  rule_count: number
  enabled_count: number
  hits_recent: number
  false_reports: number
}

export type RuleChangeAction = 'enable' | 'disable' | 'threshold'

export interface RuleChange {
  id: string
  at: string
  actor: string
  rule_id: string
  rule_name: string
  action: RuleChangeAction
  before: string
  after: string
}

export interface RuleLibrary {
  packs: RulePack[]
  rules: Rule[]
  categories: CategoryStat[]
  changes: RuleChange[]
}

export interface RuleInput {
  enabled?: boolean
  thresholds?: Record<string, number>
}

export interface RuleLibrarySource {
  getLibrary(): Promise<RuleLibrary>
  updateRule(ruleId: string, input: RuleInput): Promise<Rule>
  /** 线索旁的“误报”反馈，汇总到规则页 */
  reportFalsePositive(clueId: string, note: string): Promise<void>
}

export type { CategoryKey, TenderCategoryKey }
