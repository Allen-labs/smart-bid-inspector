import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  api: vi.fn(),
  runsList: vi.fn(),
  runsGet: vi.fn(),
  reportUrl: vi.fn((id: string, format: string) => `/api/runs/${id}/report?format=${format}`),
  excluded: vi.fn(),
  projectGet: vi.fn(),
  biddersList: vi.fn(),
  documentsList: vi.fn(),
  membersList: vi.fn(),
}))

vi.mock('@/lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/api')>()
  return { ...actual, api: mocks.api }
})
vi.mock('@/lib/api/inspection', () => ({
  findingsApi: { review: vi.fn() },
  runsApi: {
    list: mocks.runsList,
    get: mocks.runsGet,
    reportUrl: mocks.reportUrl,
    graph: vi.fn(),
    start: vi.fn(),
  },
  processApi: { excluded: mocks.excluded },
  requirementsApi: { list: vi.fn(), extract: vi.fn() },
}))
vi.mock('@/lib/api/project', () => ({
  projectsApi: { get: mocks.projectGet, list: vi.fn() },
  biddersApi: { list: mocks.biddersList },
  documentsApi: { list: mocks.documentsList },
  membersApi: { list: mocks.membersList },
}))
vi.mock('@/composables/useAuth', () => ({ useAuth: () => ({ has: () => true }) }))

import { liveSource } from '@/lib/data/live'

const coverage = ['B1', 'B2', 'B3', 'B4', 'B10', 'B6', 'B5', 'B7', 'B8'].map((category) => ({
  category,
  name: category,
  status: '已核',
  findings: 1,
  missing: '',
}))

function finding(id: string, title: string, reviewStatus = 'pending') {
  return {
    id,
    run_id: 'run',
    project_id: 'p1',
    stage: 'mid',
    rule_id: 'B1-01',
    category: 'B1',
    category_name: '同人编制',
    title,
    grade: '疑似异常',
    confidence: 0.8,
    reason: `${id} 的判断`,
    fact: `${id} 的事实`,
    other_explanations: '',
    suggestion: '核实',
    basis: '',
    judged_by: 'rule',
    evidence: [
      {
        document_id: `doc-${id}`,
        file_name: `${id}.docx`,
        bidder_id: 'b1',
        bidder_name: '甲公司',
        page_no: 1,
        bbox: null,
        quote: `${id} 的原文`,
      },
      {
        document_id: `doc-other-${id}`,
        file_name: `other-${id}.docx`,
        bidder_id: 'b2',
        bidder_name: '乙公司',
        page_no: 2,
        bbox: null,
        quote: '相同内容',
      },
    ],
    document_id: null,
    bidder_id: null,
    review_status: reviewStatus,
    review_note: reviewStatus === 'accepted' ? '已经复核' : '',
    reviewer: reviewStatus === 'accepted' ? '复核员' : null,
    reviewer_name: null,
    reviewed_at: reviewStatus === 'accepted' ? '2026-12-16T09:00:00Z' : null,
    review_history:
      reviewStatus === 'accepted'
        ? [{ id: 1, action: 'accept', note: '已经复核', reviewer: '复核员', created_at: '2026-12-16T09:00:00Z', old_grade: '疑似异常', new_grade: null }]
        : [],
    rule_strength: 'strong',
    model: null,
    citation_check: null,
    fusion: null,
    channel: 'finding',
    excluded_reason: null,
    created_at: '2026-12-16T08:00:00Z',
  }
}

function withParties(item: ReturnType<typeof finding>, parties: Array<[string, string]>) {
  const template = item.evidence[0]!
  item.evidence = parties.map(([id, name], index) => ({
    ...template,
    document_id: `doc-${item.id}-${id}`,
    bidder_id: id,
    bidder_name: name,
    page_no: index + 1,
  }))
  return item
}

function rawClue(item: ReturnType<typeof finding>, withId: boolean) {
  return {
    ...(withId ? { finding_id: item.id } : {}),
    编号: item.rule_id,
    特征: item.category_name,
    标题: item.title,
    等级: item.grade,
    事实: item.fact,
    判断理由: item.reason,
    其他合理解释: '',
    修改建议: item.suggestion,
    依据: '',
    证据: item.evidence,
    复核: item.review_status === 'accepted' ? '已采纳' : '待复核',
    复核意见: item.review_note,
  }
}

function setupReport(runId: string, findings: Array<ReturnType<typeof finding>>, withIds: boolean) {
  const judgement = {
    available: true,
    reason: '',
    headline: '稳定引用测试',
    clues: findings.map((item, index) => ({
      n: index + 1,
      ...(withIds ? { finding_id: item.id } : {}),
      rule_id: item.rule_id,
      title: item.title,
      grade: item.grade,
      parties: ['甲公司', '乙公司'],
      fact: item.fact,
    })),
    points: [
      {
        text: '引用最后一条',
        clues: [findings.length],
        ...(withIds ? { finding_ids: [findings[findings.length - 1]!.id] } : {}),
      },
    ],
    groups: [] as Array<{ parties: string[]; chain: string; assessment: string; next: string }>,
    next_steps: [],
    search_suggestions: [],
  }
  const run = {
    id: runId,
    project_id: 'p1',
    stage: 'mid',
    status: 'succeeded',
    mode: 'rule+model',
    summary: { rating: '疑似异常', rating_reason: '测试评级理由', coverage, notes: [], judgement },
    finding_count: findings.length,
    started_at: '2026-12-16T08:00:00Z',
    created_at: '2026-12-16T08:00:00Z',
    finished_at: '2026-12-16T09:00:00Z',
  }
  const reportJson = {
    封面: { 分析阶段: '投标文件分析', 编制人: '张工', 复核人: '尚未复核', 报告日期: '2026-12-16' },
    汇总: run.summary,
    线索: [...findings].reverse().map((item) => rawClue(item, withIds)),
    问题大类: { 行: [] },
    关联关系: { 列: ['主体', '关系', '对象', '证据', '关系类型'], 行: [], 说明: '已查范围内未发现关联关系' },
    复核记录: [],
    附录: {},
    分析过程: [],
  }
  mocks.projectGet.mockResolvedValue({
    id: 'p1',
    name: '测试项目',
    industry: 'lighting',
    procurement_mode: '公开招标',
    bidder_count: 2,
    document_count: 2,
    created_at: '2026-12-01T00:00:00Z',
  })
  mocks.runsList.mockResolvedValue([run])
  mocks.runsGet.mockResolvedValue({ ...run, findings, steps: [] })
  mocks.membersList.mockResolvedValue([])
  mocks.biddersList.mockResolvedValue({ items: [{ id: 'b1', name: '甲公司' }, { id: 'b2', name: '乙公司' }], total: 2 })
  mocks.documentsList.mockResolvedValue({ items: [], total: 0 })
  mocks.excluded.mockResolvedValue([{ ...finding('excluded', '公共素材'), id: 'excluded', channel: 'excluded', excluded_reason: '公共素材' }])
  mocks.api.mockResolvedValue(reportJson)
  return { run, reportJson }
}

beforeEach(() => {
  vi.clearAllMocks()
  Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: vi.fn(() => 'blob:live-report') })
  Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: vi.fn() })
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('正式报告 JSON 的页面组装', () => {
  it('优先 finding_id 匹配重复标题，并保留完整分析的组数、覆盖、排除与复核信息', async () => {
    const first = finding('finding-first', '重复标题')
    const second = finding('finding-second', '重复标题', 'accepted')
    setupReport('run-new', [first, second], true)

    const report = await liveSource.getReport('p1', 'run-new')
    expect(report.clues?.map((item) => item.id).sort()).toEqual([first.id, second.id])
    expect(Object.fromEntries(report.clues!.map((item) => [item.id, item.fact]))).toEqual({
      [first.id]: first.fact,
      [second.id]: second.fact,
    })
    expect(report.judgement?.points[0]?.finding_ids).toEqual([second.id])
    expect(report.judgement?.clueIndex[0]?.finding_id).toBe(first.id)
    expect(report.summary.group_count).toBe(1)
    expect(report.summary.analysed).toBe(9)
    expect(report.summary.excluded_count).toBe(1)
    expect(report.summary.paragraphs.length).toBeGreaterThan(1)
    expect(report.issues).toHaveLength(1)
    expect(report.reviews).toHaveLength(1)
  })

  it('历史运行仅在 rule_id 与标题唯一匹配时还原 Finding.id', async () => {
    const first = finding('legacy-first', '唯一标题甲')
    const second = finding('legacy-second', '唯一标题乙')
    setupReport('run-legacy-unique', [first, second], false)
    const report = await liveSource.getReport('p1', 'run-legacy-unique')
    expect(Object.fromEntries(report.clues!.map((item) => [item.id, item.title]))).toEqual({
      [first.id]: first.title,
      [second.id]: second.title,
    })
  })

  it('历史同规则同标题存在歧义时不按数组位置猜测', async () => {
    const first = finding('ambiguous-first', '重复标题')
    const second = finding('ambiguous-second', '重复标题')
    setupReport('run-legacy-ambiguous', [first, second], false)
    const report = await liveSource.getReport('p1', 'run-legacy-ambiguous')
    expect(report.clues?.every((item) => item.id.startsWith('r-'))).toBe(true)
  })

  it('无序号引用的关联组按主体补齐，报价统计不另拆组', async () => {
    const first = finding('group-first', '文件同源')
    const second = withParties(finding('group-second', '加密锁相同'), [['b1', '甲公司'], ['b3', '丙公司']])
    const third = withParties(finding('group-third', '报价等差'), [['b1', '甲公司'], ['b2', '乙公司'], ['b3', '丙公司']])
    const fourth = withParties(finding('group-fourth', '报价离散度'), [['b1', '甲公司'], ['b2', '乙公司'], ['b3', '丙公司'], ['b4', '丁公司']])
    third.rule_id = 'B3-06'
    fourth.rule_id = 'B3-08'
    const { run } = setupReport('run-groups', [first, second, third, fourth], true)
    run.summary.judgement.groups = [
      { parties: ['甲公司', '乙公司'], chain: '文件同源', assessment: '', next: '' },
      { parties: ['甲公司', '丙公司'], chain: '锁号重合', assessment: '', next: '' },
      { parties: ['甲公司', '乙公司', '丙公司'], chain: '报价规律', assessment: '', next: '' },
    ]
    run.summary.judgement.points = [{ text: '第一组文件同源', clues: [1], finding_ids: [first.id] }]
    mocks.biddersList.mockResolvedValue({
      items: [
        { id: 'b1', name: '甲公司' },
        { id: 'b2', name: '乙公司' },
        { id: 'b3', name: '丙公司' },
        { id: 'b4', name: '丁公司' },
      ],
      total: 4,
    })

    const report = await liveSource.getReport('p1', 'run-groups')
    expect(report.summary.group_count).toBe(3)
    expect(report.issues.map((group) => group.clues.length)).toEqual([1, 1, 2])
    expect(report.issues[2]?.clues.map((clue) => clue.id).sort()).toEqual([third.id, fourth.id].sort())
  })
})

describe('服务端报告下载', () => {
  it('检查 HTTP 与 Content-Type，取得非空 PDF Blob 后才下载', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response('%PDF-1.7', {
        status: 200,
        headers: { 'Content-Type': 'application/pdf', 'Content-Disposition': "attachment; filename*=UTF-8''report.pdf" },
      }),
    )
    vi.stubGlobal('fetch', fetchMock)
    await liveSource.exportReport('p1', 'run-export', 'pdf')
    expect(fetchMock).toHaveBeenCalledWith('/api/runs/run-export/report?format=pdf', expect.anything())
    expect(URL.createObjectURL).toHaveBeenCalledOnce()
  })

  it('复用统一 401 错误处理并发出登录失效事件', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ code: 'AUTH_REQUIRED', message: '请重新登录' }), {
          status: 401,
          headers: { 'Content-Type': 'application/json' },
        }),
      ),
    )
    const unauthorized = vi.fn()
    window.addEventListener('inspector:unauthorized', unauthorized, { once: true })
    await expect(liveSource.exportReport('p1', 'run-401', 'docx')).rejects.toMatchObject({ status: 401, code: 'AUTH_REQUIRED' })
    expect(unauthorized).toHaveBeenCalledOnce()
    expect(URL.createObjectURL).not.toHaveBeenCalled()
  })

  it('HTTP 200 但返回 HTML 或空 Blob 都不能算导出成功', async () => {
    const html = vi.fn().mockResolvedValue(new Response('<html>登录页</html>', { status: 200, headers: { 'Content-Type': 'text/html' } }))
    vi.stubGlobal('fetch', html)
    await expect(liveSource.exportReport('p1', 'run-html', 'pdf')).rejects.toThrow(/Content-Type|格式|返回/)
    expect(URL.createObjectURL).not.toHaveBeenCalled()

    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('', { status: 200, headers: { 'Content-Type': 'application/pdf' } })))
    await expect(liveSource.exportReport('p1', 'run-empty', 'pdf')).rejects.toThrow(/空|内容/)
    expect(URL.createObjectURL).not.toHaveBeenCalled()
  })
})
