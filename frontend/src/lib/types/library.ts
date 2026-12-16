/**
 * 规则库的数据契约：与后端 GET /api/rules、PUT /api/rules/{code} 一一对应。
 * 规则内容（编号、名称、等级、依据、判定信号）以领域包为准；enabled 与 strength 是
 * 规则库里的设置，分析引擎每次运行都照此执行；hits 是各项目最近一次分析里的真实命中数。
 */
import type { IndustryKey } from './analysis'

/** 行业包代号。规则库现在只有一个领域包；这个别名留给内置项目卡片的 pack 字段用 */
export type PackKey = 'baseline' | IndustryKey

/** 规则处在哪个阶段：招标文件规则（分析招标文件）与投标文件规则（投标文件之间比对） */
export type RuleStage = 'pre' | 'mid'

/** 强度：强证据参与风险等级与模型意见，弱信号只提示 */
export type RuleStrength = 'strong' | 'weak'

export interface Rule {
  /** 规则编号，如 B1-01、A3-02。只允许在规则库页显示 */
  code: string
  stage: RuleStage
  /** 类别代号，如 B1、A3 */
  category: string
  /** 类别名称，后端按领域包给出 */
  category_name: string
  name: string
  /** 等级名，如「重点核查」「重点关注」「一般关注」 */
  grade: string
  /** 依据：法规全称加条款，一条字符串 */
  basis: string
  /** 判定信号：招标文件规则是逐条正则；投标文件规则由引擎内置比对，这里为空 */
  patterns: string[]
  /** 领域包里的默认强度 */
  pack_strength: RuleStrength
  /** 现在生效的强度：规则库设过就是规则库的，没设过就是领域包默认值 */
  strength: RuleStrength
  /** 停用的规则不出线索 */
  enabled: boolean
  effective_from: string | null
  effective_to: string | null
  /** 是否属于法定「视为串通」情形 */
  statutory: boolean
  /** 命中后是否送模型排除公共素材 */
  model_review: boolean
  /** 这一类规则依赖什么资料；空表示本系统可自行判定 */
  needs: string
  /** 规则自身的使用边界说明 */
  note: string
  /** 各项目最近一次分析里的命中数（已排除的不算） */
  hits: number
  /** 规则库里有没有这条规则的设置记录 */
  in_library: boolean
}

export interface RuleLibrary {
  items: Rule[]
  total: number
  /** 当前领域包的代号，如 lighting-maintenance */
  pack: string
  /** 规则包版本 */
  version: string
  counts: {
    /** 招标文件规则条数 */
    pre: number
    /** 投标文件规则条数 */
    mid: number
    /** 已停用条数 */
    disabled: number
  }
}

export interface RuleInput {
  enabled?: boolean
  strength?: RuleStrength
}

export interface RuleLibrarySource {
  /** stage 省略时返回全部规则；页面取全量后自己分组筛选 */
  getLibrary(stage?: RuleStage): Promise<RuleLibrary>
  /** 停用、启用或调整强度。下一次分析起生效，已出的结论与报告不变 */
  updateRule(code: string, input: RuleInput): Promise<Rule>
}


/** 规则模板：一组规则的启停与强度配置，可按项目加载 */
export interface RuleTemplate {
  id: string
  name: string
  description: string
  builtin: boolean
  rules: Record<string, { enabled?: boolean; strength?: RuleStrength }>
  enabled_count: number
  strong_count: number
  updated_at?: string | null
}
