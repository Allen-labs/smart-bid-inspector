/**
 * 知识库的数据契约。回答：这个手法怎么判断，依据是什么。
 * 首屏是手法库；法规、案例、术语是集合；规则直接取规则库里的。
 */

export type KnowledgeKind = 'technique' | 'regulation' | 'case' | 'term' | 'rule'

/** 一种围标串标手法 */
export interface Technique {
  id: string
  name: string
  /** 也叫什么 */
  aliases: string[]
  /** 一两句话说清手法是怎么回事 */
  summary: string
  /** 对应八项特征的哪几类 */
  categories: CategoryKeyAlias[]
  /** 对应规则库里的规则编号 */
  rules: string[]
  /** 识别信号 */
  signals: string[]
  /** 需要哪些数据才能判断 */
  needs: Array<{ label: string; detail: string }>
  /** 排除项：这些情况不算 */
  exclusions: string[]
  /** 法规依据：指向法规条目，加一句说明 */
  regulations: Array<{ id: string; note: string }>
  /** 典型情形：指向案例条目 */
  cases: string[]
  /** 发现后先核实什么 */
  next_steps: string[]
}

type CategoryKeyAlias = 'B1' | 'B2' | 'B3' | 'B4' | 'B10' | 'B6' | 'B5' | 'B7' | 'B8'

/** 一条法规 */
export interface Regulation {
  id: string
  /** 法律、法规或规章的全名 */
  title: string
  /** 条款，如“第三十七条” */
  article: string
  /** 这一条的要点，一条一句 */
  points: string[]
  /** 管的是投标文件分析、招标文件体检，还是都管 */
  applies_to: 'mid' | 'pre' | 'both'
  /** 一句话说明这一条和围标串标的关系 */
  summary: string
  /** 官方来源链接；种子法规都有 */
  source_url?: string | null
  /** 生效时间 */
  effective_from?: string | null
}

/** 一个典型情形 */
export interface CaseEntry {
  id: string
  title: string
  year: number
  industry: string
  /** 事情经过，一段一句 */
  story: string[]
  /** 怎么发现的 */
  found_by: string
  /** 最后怎么处理 */
  outcome: string
  /** 用到了哪些手法 */
  techniques: string[]
}

/** 一个术语 */
export interface Term {
  id: string
  name: string
  definition: string
  related: string[]
}

export interface KnowledgeBase {
  techniques: Technique[]
  regulations: Regulation[]
  cases: CaseEntry[]
  terms: Term[]
}

export interface KnowledgeSource {
  getBase(): Promise<KnowledgeBase>
}
