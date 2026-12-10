/**
 * 知识库：三层（公用知识、领域知识、项目知识）与九个集合。
 * 前三个集合（项目文档、企业资料、内部制度）是本单位持续沉淀的内部知识；
 * 后六个（法规、规则、标准、范例、案例、术语）是随系统发布的依据与做法。
 * 字段按《接口与数据契约》3.6，并与后端 app/knowledge/models.py 的实际列对齐；
 * 后端没有的字段一律标为可选，界面按“未标注”显示，不凭空补齐。
 */

export type KnowledgeCollection = 'document' | 'company' | 'policy' | 'regulation' | 'rule' | 'standard' | 'example' | 'case' | 'term'
export type KnowledgeLayer = 'shared' | 'domain' | 'project'
export type KnowledgeStatus = 'draft' | 'pending' | 'published' | 'deprecated' | 'replaced'

/** 措辞强度：决定一条依据能说到什么程度。取值与后端 app/knowledge/constants.py 一致。 */
export type KnowledgeWording = 'prohibitive' | 'determinative' | 'presumptive' | 'procedural'
/** 可信度：官方原文、转载、二手、推断。 */
export type KnowledgeCredibility = 'official' | 'reprint' | 'secondary' | 'inferred'
/** 规则强度：强规则单独即可定级，弱规则需要模型或证据支持。 */
export type KnowledgeStrength = 'strong' | 'weak'
/** 版本状态：后端 KnowledgeVersion.state 的取值。 */
export type KnowledgeVersionState = 'draft' | 'pending' | 'approved' | 'published' | 'superseded'
/** 提交范围：global 的发布、修改、废止需要第二人确认。 */
export type KnowledgeVersionScope = 'domain' | 'global'

export interface KnowledgeCollectionInfo {
  key: KnowledgeCollection
  label: string
  /** 各层级的条目数；后端没给时前端按“未标注”显示，不写死。 */
  layers: Partial<Record<KnowledgeLayer, number>>
  /** 九个集合合计条数 */
  count?: number
  /** 其中已发布的条数 */
  published?: number
}

export interface KnowledgeVersion {
  id: string
  item_id?: string | null
  version_no: number
  content: string
  /** 上传原件的存放位置；后端没有原件入口时界面只显示“原件入口暂未开放” */
  file_id: string | null
  created_by: string
  created_at: string
  /** 起草人姓名；后端没给时不显示编号，只写“未记录姓名” */
  created_by_name?: string | null
  /** 版本说明（这次改了什么）；后端当前没有这一列，界面不展示空标题 */
  note?: string | null
  state?: KnowledgeVersionState | string | null
  scope?: KnowledgeVersionScope | string | null
  embedding_status?: string | null
}

export interface KnowledgeReview {
  id: string
  item_id?: string | null
  version_id: string
  decision: 'approve' | 'reject'
  note: string
  reviewer: string
  at: string
  reviewer_name?: string | null
  /** 审核针对第几版；后端没给时前端按版本编号反查 */
  version_no?: number | null
}

export interface KnowledgeItem {
  id: string
  collection: KnowledgeCollection
  layer: KnowledgeLayer
  domain: string | null
  project_id: string | null
  title: string
  source: string | null
  source_url: string | null
  legal_level: string | null
  effective_from: string | null
  effective_to: string | null
  wording: KnowledgeWording | string | null
  /** 后端可能给四档取值，也可能给数值；两种都如实显示。 */
  credibility: KnowledgeCredibility | string | number | null
  status: KnowledgeStatus
  current_version_id: string | null
  published_version_id?: string | null
  replaced_by: string | null
  created_by: string
  reviewed_by: string | null
  published_at: string | null
  created_at: string
  updated_at: string
  /** 列表里带出来的当前版本号；没有时界面显示“—” */
  version_no?: number | null
  project_name?: string | null
  created_by_name?: string | null
  reviewed_by_name?: string | null
  /** 被哪一条替代（废止时指定）；列表与详情都可能带标题 */
  replaced_by_title?: string | null
  /** 规则管理用的三项：强度、启停、命中次数 */
  strength?: KnowledgeStrength | string | null
  enabled?: boolean | null
  hit_count?: number | null
  /** 项目知识四类：requirements | precedents | suppliers | clarifications */
  project_kind?: string | null
  /** 来源标识：种子幂等、沉淀来源，可追溯 */
  origin?: string | null
  /** 关联法规失效后，这条规则要复核 */
  needs_recheck?: boolean | null
  recheck_reason?: string | null
}

export interface KnowledgeItemDetail extends KnowledgeItem {
  versions: KnowledgeVersion[]
  reviews: KnowledgeReview[]
  /** 当前版本（含草稿）；后端返回 current_version */
  current: KnowledgeVersion | null
  /** 已发布生效的那一版；没有发布过时为 null */
  published?: KnowledgeVersion | null
  /** 关联规则：以本条目为依据的规则；后端只对法规条目返回 */
  related_rules?: Array<{ id: string; name: string; rule_id?: string | null; enabled?: boolean }>
}

/** 审核队列的一条：后端 review_queue 返回 {item, version}。 */
export interface KnowledgeQueueEntry {
  item: KnowledgeItem
  version: KnowledgeVersion
}

/** 检索结果里的冲突标注：后端用 with_item_id / relation / note。 */
export interface KnowledgeConflict {
  with_item_id?: string | null
  relation?: string | null
  item_id?: string | null
  title?: string | null
  note: string
}

export interface KnowledgeSearchHit {
  item_id: string
  version_id: string
  chunk_id: string
  text: string
  page_no: number | null
  bbox: [number, number, number, number] | null
  clause_no: string | null
  title: string
  collection: KnowledgeCollection
  layer: KnowledgeLayer
  score: number
  layer_weight: number
  /** 相关度过低：只能作参考，不能据此下结论 */
  insufficient: boolean
  conflicts: KnowledgeConflict[]
  /** 契约 3.6 的检索结果没有来源字段；后端补上时界面直接显示，没补时显示条目标题 */
  source?: string | null
  source_url?: string | null
  file_id?: string | null
  status?: KnowledgeStatus | string | null
}

export type PromotionStatus = 'pending' | 'approved' | 'rejected'

export interface KnowledgePromotion {
  id: string
  source_type: string
  source_id: string | null
  project_id: string | null
  proposed_layer: KnowledgeLayer
  proposed_collection: KnowledgeCollection
  content: string
  note: string
  status: PromotionStatus
  created_by: string
  created_at: string
  created_by_name?: string | null
  project_name?: string | null
  /** 来源的文字说明（哪条线索、哪次复核）；后端没给时按来源类型显示 */
  source_label?: string | null
  decided_by?: string | null
  decided_by_name?: string | null
  decided_at?: string | null
  decision_note?: string | null
  /** 通过后生成的条目 */
  item_id?: string | null
  /** 候选标题与来源，随候选一起提交 */
  title?: string | null
  source?: string | null
  extra?: Record<string, unknown>
}

export interface KnowledgeRule {
  id: string
  rule_id: string | null
  name: string
  domain: string | null
  enabled: boolean
  strength: KnowledgeStrength
  effective_from: string | null
  effective_to: string | null
  hit_count: number
  status: KnowledgeStatus
  collection?: KnowledgeCollection | null
  /** 规则对应的知识条目；规则以库内已发布版本为准 */
  item_id?: string | null
  item_title?: string | null
  version_no?: number | null
  needs_recheck?: boolean | null
  recheck_reason?: string | null
}

/* ───────── 以下为过渡期沿用的旧接口类型（/api/kb），新接口交付后删除 ───────── */

export interface KbCollection {
  key: string
  label: string
  count: number
}

/** 文档状态由后端给出，前端不写死枚举，未知值原样显示。 */
export interface KbDocument {
  id: string
  collection: string
  title: string
  source: string | null
  legal_level: string | null
  effective_from: string | null
  effective_to: string | null
  status: string
  chunk_count: number
  created_at: string
}

export interface KbSearchHit {
  chunk_id: string
  document_id: string
  document_title: string
  collection: string
  clause_no: string | null
  page_no: number | null
  bbox: [number, number, number, number] | null
  text: string
  score: number
  source: string | null
}

export interface KbSeedResult {
  added: number
}
