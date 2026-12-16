import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'

import ReportPaper from '@/components/report/ReportPaper.vue'
import type { AnalysisReport, ProjectJudgement, ReportClue } from '@/lib/types/analysis'

function clue(id: string, title = '重复标题'): ReportClue {
  return {
    id,
    rule_id: 'B1-01',
    category: 'B1',
    category_name: '同人编制',
    title,
    grade: '疑似异常',
    fact: `${id} 的事实`,
    reason: '需分析',
    other_explanations: '',
    suggestion: '',
    basis: '',
    model_opinion: null,
    model_reason: null,
    review_status: 'pending',
    review_note: '',
    evidence: [],
  }
}

function judgement(rows: ProjectJudgement['clueIndex'], point: ProjectJudgement['points'][number]): ProjectJudgement {
  return {
    available: true,
    reason: '',
    headline: '测试结论',
    points: [point],
    groups: [],
    next_steps: [],
    search_suggestions: [],
    stage: 'mid',
    clueIndex: rows,
    model: null,
    latency_ms: 0,
    dropped: 0,
  }
}

function reportWith(clues: ReportClue[], judgement: ProjectJudgement | null): AnalysisReport {
  return {
    project: { id: 'p1', name: '测试项目', industry: 'lighting', procurement_mode: '公开招标' },
    run_id: 'run-1',
    generated_at: '2026-12-16T10:00:00Z',
    grade: '疑似异常',
    summary: { bidder_count: 2, document_count: 2, group_count: 1, clue_count: clues.length, excluded_count: 0, analysed: 8, paragraphs: [] },
    issues: [],
    graph: { nodes: [], edges: [] },
    unanalysed: [],
    record: { operator: '张工', reviewer: null, date: null },
    reviews: [],
    clues,
    judgement,
  }
}

const stubs = {
  BrandMark: { template: '<span />' },
  GradePill: { props: ['grade'], template: '<span>{{ grade }}</span>' },
}

describe('报告摘要引用', () => {
  it('新运行按 finding_id 精确链接，不受清单排序和重复标题影响', () => {
    const first = clue('finding-first')
    const second = clue('finding-second')
    const synthesis = judgement(
      [
        { n: 1, finding_id: second.id, rule_id: second.rule_id, title: second.title, grade: second.grade, parties: [], fact: '' },
        { n: 2, finding_id: first.id, rule_id: first.rule_id, title: first.title, grade: first.grade, parties: [], fact: '' },
      ],
      { text: '引用模型意见中的第一条 [1]', clues: [1], finding_ids: [second.id] },
    )
    const wrapper = mount(ReportPaper, { props: { report: reportWith([first, second], synthesis) }, global: { stubs } })

    expect(wrapper.get('.rp-refs a').attributes('href')).toBe('#report-finding-finding-second')
    expect(wrapper.find('#report-finding-finding-second').exists()).toBe(true)
    expect(wrapper.findAll('[id^="report-finding-"]')).toHaveLength(2)
  })

  it('历史运行只在 rule_id 与完整标题唯一匹配时回退', () => {
    const first = clue('finding-first', '唯一标题')
    const second = clue('finding-second', '另一个标题')
    const synthesis = judgement(
      [{ n: 1, rule_id: second.rule_id, title: second.title, grade: second.grade, parties: [], fact: '' }],
      { text: '历史引用 [1]', clues: [1] },
    )
    const wrapper = mount(ReportPaper, { props: { report: reportWith([first, second], synthesis) }, global: { stubs } })
    expect(wrapper.get('.rp-refs a').attributes('href')).toBe('#report-finding-finding-second')
  })

  it('历史同规则同标题有歧义时不猜引用目标', () => {
    const synthesis = judgement(
      [{ n: 1, rule_id: 'B1-01', title: '重复标题', grade: '疑似异常', parties: [], fact: '' }],
      { text: '不能确定是哪一条 [1]', clues: [1] },
    )
    const wrapper = mount(ReportPaper, {
      props: { report: reportWith([clue('finding-first'), clue('finding-second')], synthesis) },
      global: { stubs },
    })
    expect(wrapper.find('.rp-refs a').exists()).toBe(false)
  })
})

describe('报告版面', () => {
  it('提供紧凑模式，且关系表存在时不同时显示未发现关联', async () => {
    const report = reportWith([clue('finding-first')], null)
    report.relation_columns = ['主体', '关系', '对象', '证据', '关系类型']
    report.relation_rows = [{ 主体: '甲公司', 关系: '同一作者', 对象: '乙公司', 证据: '甲.docx', 关系类型: '文件/行为证据' }]
    const wrapper = mount(ReportPaper, { props: { report }, global: { stubs } })

    expect(wrapper.text()).not.toContain('已查范围内未发现关联关系')
    const toggle = wrapper.get('[data-testid="compact-toggle"]')
    await toggle.trigger('click')
    expect(wrapper.find('.rp-compact').exists()).toBe(true)
  })
})
