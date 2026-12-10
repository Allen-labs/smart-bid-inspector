/**
 * 夹具内部的类型：一个项目的全部数据放在一个文件里。
 */
import type {
  AnalysisResult,
  MaterialItem,
  ProjectDetail,
  RelationGraph,
  TenderCheckResult,
} from '@/lib/types/analysis'
import type { DocRef, PlatformTable } from './helpers'

export interface FixtureBidder {
  id: string
  name: string
}

export interface ProjectFixture {
  /** 项目信息 */
  card: Omit<ProjectDetail, 'source' | 'hardest_evidence'> & { hardest_evidence?: string | null }
  bidders: FixtureBidder[]
  /** 证据要引用的全部材料 */
  documents: DocRef[]
  /** 材料页的列表 */
  materials: MaterialItem[]
  /** 开标记录导出表；没有上传时为 null */
  platform: PlatformTable | null
  /** 待补数据的编号，见 catalog 的 MISSING。八项特征里哪些没分析，以它为准 */
  missingKeys: string[]
  /** 还没有完成过的分析时为 null。八项覆盖与待补数据由这里的内容算出来 */
  analysis: Omit<AnalysisResult, 'project_id' | 'run_id' | 'categories' | 'missing'> | null
  /** 历次分析的开始时间，新的在前 */
  runStartedAt: string[]
  tenderCheck: TenderCheckResult
  /** 打开时演示一次分析过程，走完得到上面的结果 */
  simulateRunOnOpen?: boolean
}

/** 生成图数据的简写：投标人为大节点，其余为小节点 */
export const bidderNode = (bidder: FixtureBidder, extra?: { grade?: ProjectDetail['grade']; sub?: string }): RelationGraph['nodes'][number] => ({
  id: bidder.id,
  kind: 'bidder',
  label: bidder.name,
  bidder_id: bidder.id,
  ...extra,
})
