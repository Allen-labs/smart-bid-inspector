/**
 * 页面取数据的入口。analysisSource 是混合实现：内置项目（source: 'fixture'）走夹具，
 * 其余项目走真实接口（./live，上传、解析、原文、分析都调现有后端）。页面不关心背后是哪一份。
 */
import { FIXTURE_PROJECTS, fixtureSource } from '@/fixtures'
import { liveSource } from '@/lib/data/live'
import { liveAgentSource } from '@/lib/data/agentLive'
import { liveRuleLibrary } from '@/lib/data/rulesLive'
import { fixturesEnabled } from '@/lib/data/features'
import { liveRetrievalApi } from '@/lib/data/retrievalLive'
import { overviewApi } from '@/lib/api/overview'
import type { DataSource, OverviewData } from '@/lib/types/analysis'
import type { AgentSource, RetrievalSourceApi } from '@/lib/types/agent'
import type { RuleLibrarySource } from '@/lib/types/library'

const FIXTURE_IDS = new Set(FIXTURE_PROJECTS.map((project) => project.card.id))
/** 夹具里有的项目走夹具，其余按真实项目处理 */
const isFixture = (id: string): boolean => FIXTURE_IDS.has(id)
/** 页面要按来源换一种读法时（例如实体关系页）用它判断，不必自己再维护一份编号 */
export const isFixtureProject = (id: string): boolean => isFixture(id)

/** 分析：总览、项目、材料、分析、报告。总览走 /api/overview 真实接口，项目其余部分按来源分流。 */
export const analysisSource: DataSource = {
  async overview(): Promise<OverviewData> {
    // 总览已换成 /api/overview（后端按用户数据范围算好）。
    // 页面经 composables/useOverviewData.ts 直连新接口；这里只为满足 DataSource 的形状保留转调。
    // 旧 OverviewData 类型只剩夹具实现还在用，删不得，转调处做一次类型衔接。
    return (await overviewApi.get()) as unknown as OverviewData
  },
  async listProjects() {
    if (!(await fixturesEnabled())) {
      return liveSource.listProjects().catch(() => [])
    }
    const fixtures = await fixtureSource.listProjects()
    let live: Awaited<ReturnType<typeof liveSource.listProjects>> = []
    try {
      live = await liveSource.listProjects()
    } catch {
      // 后端没起来或还没有真实项目：只给内置项目，不拦页面
    }
    return [...fixtures, ...live]
  },
  getProject: (id) => (isFixture(id) ? fixtureSource.getProject(id) : liveSource.getProject(id)),
  getMaterials: (projectId) => (isFixture(projectId) ? fixtureSource.getMaterials(projectId) : liveSource.getMaterials(projectId)),
  getAnalysis: (projectId, runId) => (isFixture(projectId) ? fixtureSource.getAnalysis(projectId, runId) : liveSource.getAnalysis(projectId, runId)),
  getProgress: (projectId) => (isFixture(projectId) ? fixtureSource.getProgress(projectId) : liveSource.getProgress(projectId)),
  listRuns: (projectId) => (isFixture(projectId) ? fixtureSource.listRuns(projectId) : liveSource.listRuns(projectId)),
  startAnalysis: (projectId) => (isFixture(projectId) ? fixtureSource.startAnalysis(projectId) : liveSource.startAnalysis(projectId)),
  reviewGroup: (projectId, groupId, input) =>
    isFixture(projectId) ? fixtureSource.reviewGroup(projectId, groupId, input) : liveSource.reviewGroup(projectId, groupId, input),
  getReport: (projectId, runId) => (isFixture(projectId) ? fixtureSource.getReport(projectId, runId) : liveSource.getReport(projectId, runId)),
  exportReport: (projectId, runId, format) =>
    isFixture(projectId) ? fixtureSource.exportReport(projectId, runId, format) : liveSource.exportReport(projectId, runId, format),
  getTenderCheck: (projectId, runId) => (isFixture(projectId) ? fixtureSource.getTenderCheck(projectId) : liveSource.getTenderCheck(projectId, runId)),
  runTenderCheck: (projectId) => (isFixture(projectId) ? fixtureSource.runTenderCheck(projectId) : liveSource.runTenderCheck(projectId)),
}

/* ---------------------------------- 规则库 ---------------------------------- */

/**
 * 规则库只读真实接口（/api/rules，实现在 rulesLive.ts）：启停与强度存在后端，
 * 分析引擎每次运行照此执行；命中数来自各项目最近一次分析。没有夹具可退——
 * 后端连不上时规则库页显示出错与重试，不拿本地假数据顶替。
 */
export const ruleLibrarySource: RuleLibrarySource = liveRuleLibrary

/* ---------------------------------- 智能体 ---------------------------------- */

/**
 * 智能体页只读真实接口：工作记录、能力三层与边界都来自 /api/assistant/judgements（实现在 agentLive.ts）。
 * 以前这层的连通探测用随机数、外部智能体开关没有后端，都是假动作，已随夹具一起删除。
 */
export const agentSource: AgentSource = liveAgentSource

/* ---------------------------------- 检索平台 ---------------------------------- */

/**
 * 检索平台只读真实接口（/api/verifiers、/api/credentials、/api/network/policy、
 * /api/projects/{id}/verifications，实现在 retrievalLive.ts）。以前后端连不上会退回
 * 内存夹具（假检索源、假凭据、随机数冒充的试连），现在删掉：后端不可达时页面
 * 显示出错与重试，绝不展示假数据。
 */
export const retrievalSourceApi: RetrievalSourceApi = liveRetrievalApi
