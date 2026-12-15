/**
 * 总览指挥台的接口类型，与 GET /api/overview 的返回一一对应。
 * 界面上每个数字都从这里取；接口没有的字段不造。
 */

/** 指标卡的五个固定键位；to 为空表示这个数没有可去的列表页 */
export type OverviewMetricKey = 'projects' | 'analysed' | 'clues' | 'pending' | 'running'

export interface OverviewMetric {
  key: OverviewMetricKey
  label: string
  value: number
  /** 这个数怎么算出来的，悬停或副标题里给人看 */
  how: string
  /** 可跳转的站内地址；null 表示不可点 */
  to: string | null
}

/** 五档风险等级的项目数：各项目最近一次分析的风险等级，各算一次 */
export interface OverviewGradeCount {
  grade: string
  count: number
}

/** 一个规则类别的命中情况：命中数与这一类还没分析的项目数。标中给八项，标前给七个类别 */
export interface OverviewCategory {
  key: string
  name: string
  hits: number
  unanalysed_projects: number
}

/** 命中最多的特征：界面只显示 title，不显示编号 */
export interface OverviewTopRule {
  rule_id: string
  title: string
  count: number
}

/** 正在进行的分析：done 是已完成的步数，total 是这类分析通常的总步数（还没有完成过的分析时为空），elapsed 是已用秒数 */
export interface OverviewRunning {
  run_id: string
  project_id: string
  project_name: string
  stage: string
  stage_name: string
  started_at: string | null
  done: number
  total: number | null
  step_name: string
  elapsed: number
}

/** 最近完成的一次分析；pre 阶段的等级是招标文件体检的等级（重点关注 / 疑似风险 / 未发现异常） */
export interface OverviewRecentRun {
  run_id: string
  project_id: string
  project_name: string
  stage: string
  stage_name: string
  grade: string | null
  mode: string
  with_model: boolean
  synthesised: boolean
  clue_count: number
  finished_at: string
}

export type OverviewTodoKey = 'review' | 'unanalysed' | 'missing' | 'materials'

export interface OverviewTodoItem {
  key: OverviewTodoKey
  label: string
  value: number
  to: string
}

/** 项目的一行：状态按“在跑 → 没分析过 → 有待复核 → 已完成”推 */
export type OverviewProjectStatus = 'preparing' | 'running' | 'reviewing' | 'done'

export interface OverviewProjectRow {
  id: string
  name: string
  /** 行业是自由字符串键，展示名见总览页里的对照表 */
  industry: string | null
  industry_name?: string | null
  jurisdiction: string | null
  group_name: string | null
  owner_id: string
  status: OverviewProjectStatus
  /** 标中：投标文件分析的风险等级 */
  grade: string | null
  clue_count: number
  pending_count: number
  /** 这一项目前没核到的特征名，前几项之外的有待补齐 */
  gaps: string[]
  analysis_count: number
  last_analysis_at: string | null
  bidder_count: number
  document_count: number
  /** 标前：招标文件分析的结论（重点关注 / 疑似风险 / 未发现异常），没有分析过为 null */
  pre_grade?: string | null
  /** 标前：问题条款数 */
  pre_finding_count?: number
  /** 各特征类别的命中线索数（键是特征名，如“同人编制”） */
  trait_counts?: Record<string, number>
}

/** 智能体近几天的活动量与两项真实能力状态 */
export interface OverviewAgentActivity {
  period_days: number
  runs: number
  runs_with_model: number
  synthesised: number
  model_calls: number
  retrievals: number
  model_configured: boolean
  /** 已接通的模型名；未配置时为空 */
  model: string | null
  /** 模型配置组的人读名称 */
  model_label?: string | null
  web_search_available: boolean
}

/** 总览一次快照的全部内容 */
export interface OverviewSnapshot {
  generated_at: string
  metrics: OverviewMetric[]
  grades: OverviewGradeCount[]
  /** 标中：九个规则类别的命中 */
  categories: OverviewCategory[]
  /** 标前：七个类别的命中；没有做过招标文件分析时为空 */
  pre_categories?: OverviewCategory[]
  top_rules: OverviewTopRule[]
  running: OverviewRunning[]
  recent: OverviewRecentRun[]
  todo: OverviewTodoItem[]
  projects: OverviewProjectRow[]
  agent: OverviewAgentActivity
}
