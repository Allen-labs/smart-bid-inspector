/** 项目、投标人、材料：对应后端 app/schemas/material.py。 */

export type Jurisdiction = 'gov' | 'construction' | 'common'

export type DocumentRole = 'tender' | 'bid' | 'platform' | 'evaluation'

export type ParseStatus = 'pending' | 'parsed' | 'failed'

export interface Project {
  id: string
  name: string
  procurement_mode: string | null
  jurisdiction: Jurisdiction
  /** 行业与归口分组：列表按它们展示；未填写时为 null */
  industry?: string | null
  /** 接口给出的行业展示名；没有时按键取 */
  industry_name?: string | null
  group_name?: string | null
  stage: string
  created_at: string
  document_count: number
  bidder_count: number
  /** 负责人与指定的复核人（用户编号）；示例项目由“载入示例”生成 */
  owner_id?: string | null
  reviewer_id?: string | null
  is_sample?: boolean
  /** 下一次运行是否执行自动规则分析；默认开 */
  rule_analysis_enabled?: boolean
  /** 下一次运行是否用模型逐条复核并做项目归纳；默认开 */
  model_judgement_enabled?: boolean
  /** 下一次运行是否召回法规知识，并开放模型法规检索工具；默认开 */
  knowledge_recall_enabled?: boolean
  rule_template_id?: string | null
  archived_at?: string | null
}

export interface ProjectCreate {
  name: string
  procurement_mode?: string | null
  jurisdiction: Jurisdiction
  industry?: string | null
  group_name?: string | null
  rule_analysis_enabled?: boolean
  model_judgement_enabled?: boolean
  knowledge_recall_enabled?: boolean
}

export interface ProjectUpdate {
  name?: string
  reviewer_id?: string | null
  stage?: string
  procurement_mode?: string | null
  jurisdiction?: Jurisdiction
  /** 所属行业：决定知识库按哪个领域检索依据 */
  industry?: string | null
  /** 归口分组：列表与页头显示用 */
  group_name?: string | null
  /** 自动规则分析开关；关闭时也必须关闭模型研判 */
  rule_analysis_enabled?: boolean
  /** 模型研判开关：控制标前/标中逐条复核与项目归纳 */
  model_judgement_enabled?: boolean
  /** 法规知识召回开关：同时控制确定性召回与模型法规检索工具 */
  knowledge_recall_enabled?: boolean
  rule_template_id?: string | null
  archived?: boolean
}

export interface ProjectStats {
  projects: number
  documents: number
  bidders: number
  projects_with_materials: number
  projects_with_bidders: number
}

export interface Bidder {
  id: string
  project_id: string
  name: string
  credit_code: string | null
  package_no: string | null
  note: string | null
  created_at: string
  document_count: number
}

export type BidderCreate = Omit<Bidder, 'id' | 'project_id' | 'created_at' | 'document_count'>

export interface Document {
  id: string
  project_id: string
  bidder_id: string | null
  bidder_name: string | null
  role: DocumentRole
  title: string
  file_name: string
  mime: string
  size: number
  page_count: number
  /** 同一份材料的第几版（答疑、更正后重新上传） */
  version: number
  parse_status: ParseStatus
  created_at: string
}

/** 项目成员。role_in_project：owner 负责人、member 成员、reviewer 复核人。 */
export interface ProjectMember {
  user_id: string
  username: string
  display_name: string
  /** 全局角色；后端成员接口暂未返回，能从用户目录取到时才有值 */
  role?: string
  role_in_project: 'owner' | 'member' | 'reviewer'
  /** 项目内角色中文名；后端列表接口返回 */
  role_in_project_name?: string
  /** 加入时间；成员表暂未记录，后端接口也没有返回 */
  created_at?: string | null
}

/** 项目阶段。界面上的说法见《产品用语表》第 4 章：准备材料、审查中、复核中、已归档。 */
export type ProjectStage = 'draft' | 'running' | 'reviewed' | 'archived'

/** 批量建档的结果：这次新建的与项目里已经有的分开返回。 */
export interface BidderBatchResult {
  created: Bidder[]
  existing: Bidder[]
}

/** 拖入一个文件夹后识别出的一组：子文件夹名当作投标人名，文件夹里的文件是它的投标文件。 */
export interface FolderGroup {
  name: string
  files: File[]
}

/** 拖入内容里没有归到任何子文件夹的文件：只列出，不自动上传。 */
export interface FolderScan {
  groups: FolderGroup[]
  loose: File[]
}
