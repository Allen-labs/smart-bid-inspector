import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { Workbook } from 'exceljs'

import { exportReportFile } from '@/lib/report-export'
import type { AnalysisReport } from '@/lib/types/analysis'

const report = {
  project: { id: 'p1', name: '测试项目', industry: 'lighting', procurement_mode: '公开招标' },
  run_id: 'run-1',
  generated_at: '2026-12-16T10:00:00Z',
  grade: '疑似异常',
  summary: {
    bidder_count: 2,
    document_count: 2,
    group_count: 1,
    clue_count: 1,
    excluded_count: 0,
    analysed: 8,
    paragraphs: ['甲乙公司存在一条需分析的线索。'],
  },
  issues: [
    {
      group_id: 'g1',
      bidders: ['甲公司', '乙公司'],
      grade: '疑似异常',
      review_status: 'pending',
      conclusion: '一条线索待复核。',
      clues: [
        {
          id: 'finding-1',
          title: '文档作者相同',
          category: 'B1',
          grade: '疑似异常',
          rule_grade: '疑似异常',
          model_opinion: null,
          fact: '两家文档作者相同。',
          inference: '需排除统一代理编制。',
          next_step: '核实编制记录。',
          evidence_ids: ['E-01'],
        },
      ],
    },
  ],
  graph: { nodes: [], edges: [] },
  unanalysed: [],
  record: { operator: '张工', reviewer: null, date: null },
  reviews: [],
} as AnalysisReport

let savedBlob: Blob | null = null
let savedName = ''

beforeEach(() => {
  savedBlob = null
  savedName = ''
  Object.defineProperty(URL, 'createObjectURL', {
    configurable: true,
    value: vi.fn((blob: Blob) => {
      savedBlob = blob
      return 'blob:report-test'
    }),
  })
  Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: vi.fn() })
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
    savedName = this.download
  })
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe('浏览器报告导出', () => {
  it('PDF 不再落进 DOCX 分支；不支持时明确报错', async () => {
    await expect(exportReportFile(report, 'pdf')).rejects.toThrow(/PDF/)
    expect(savedBlob).toBeNull()
    expect(savedName).not.toMatch(/\.docx$/)
  })

  it('Excel 使用 ExcelJS 生成 Blob，并保留列宽与筛选', async () => {
    await exportReportFile(report, 'xlsx')
    expect(savedName).toBe('测试项目-线索清单.xlsx')
    expect(savedBlob).not.toBeNull()

    const workbook = new Workbook()
    await workbook.xlsx.load(await savedBlob!.arrayBuffer())
    const sheet = workbook.getWorksheet('线索清单')
    expect(sheet).toBeDefined()
    expect(sheet!.autoFilter).toBe('A1:M2')
    expect(sheet!.getColumn(1).width).toBe(8)
    expect(sheet!.getCell('E2').value).toBe('文档作者相同')
  })
})
