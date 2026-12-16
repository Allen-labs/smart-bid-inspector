/**
 * 把风险分析报告导出成 Word 或 Excel，在浏览器里直接生成文件。
 * 报告的结构固定四段：分析摘要、线索清单、关联图谱、未分析事项，另附记录单与复核记录。
 * Word 是成稿的风险分析报告；Excel 是线索清单，逐条线索一行，方便筛选与分派核实。
 */
import { CATEGORY_NAME } from '@/lib/grades'
import { traitsOf } from '@/lib/traits'
import type { AnalysisReport, ReportFormat } from '@/lib/types/analysis'

/** 八项特征里分析了几项：某项特征下的所有类别都分析了，这一项才算分析过 */
function reportTraits(report: AnalysisReport): number {
  const gaps = new Set(report.unanalysed.map((item) => item.category as string))
  return traitsOf('mid').filter((trait) => !trait.categories.some((key) => gaps.has(key))).length
}

const DISCLAIMER = '本报告只提示风险并建议人工复核。是否构成围标串标，由招标人与监管部门认定。'

const fileStem = (name: string): string => name.replace(/[\\/:*?"<>|]/g, '').trim()

function save(blob: Blob, fileName: string) {
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = fileName
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 4000)
}

/* ---------------------------------- Word ---------------------------------- */

const esc = (text: string): string =>
  text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')

/** 一段文字。heading 是节标题（四号加粗），center 用于报头，halfPoints 给标题字号（半磅） */
const paragraph = (text: string, options: { heading?: boolean; bold?: boolean; center?: boolean; halfPoints?: number } = {}): string => {
  const { heading = false, bold = false, center = false, halfPoints = 0 } = options
  const size = halfPoints || (heading ? 28 : 0)
  const needsProps = heading || bold || size
  const rPr = needsProps ? `<w:rPr>${heading || bold ? '<w:b />' : ''}${size ? `<w:sz w:val="${size}" /><w:szCs w:val="${size}" />` : ''}</w:rPr>` : ''
  const pPr = `${heading ? '<w:spacing w:before="240" w:after="120" />' : '<w:spacing w:after="120" />'}${center ? '<w:jc w:val="center" />' : ''}`
  return `<w:p><w:pPr>${pPr}</w:pPr><w:r>${rPr}<w:t xml:space="preserve">${esc(text)}</w:t></w:r></w:p>`
}

/** 版心宽：A4（11906 dxa）减去左右页边距（各 1247 dxa）。表格列宽按它换算，保证不出血 */
const USABLE_DXA = 9412

const cell = (text: string, pct: number, bold = false): string =>
  `<w:tc><w:tcPr><w:tcW w:w="${pct}" w:type="pct" />${bold ? '<w:shd w:val="clear" w:color="auto" w:fill="F2F4F7" />' : ''}</w:tcPr><w:p><w:pPr><w:spacing w:after="0" /></w:pPr><w:r>${bold ? '<w:rPr><w:b /></w:rPr>' : ''}<w:t xml:space="preserve">${esc(text)}</w:t></w:r></w:p></w:tc>`

/** 一张表。第一行是表头；列宽给相对值，按占比换算成百分比与版心列宽，尾列吸收取整余数 */
const table = (headers: string[], widths: number[], rows: string[][]): string => {
  const total = widths.reduce((sum, width) => sum + width, 0) || 1
  const pcts = widths.map((width) => Math.max(2, Math.round((width / total) * 5000)))
  pcts[pcts.length - 1] += 5000 - pcts.reduce((sum, pct) => sum + pct, 0)
  const dxa = widths.map((width) => Math.max(400, Math.round((width / total) * USABLE_DXA)))
  dxa[dxa.length - 1] += USABLE_DXA - dxa.reduce((sum, value) => sum + value, 0)
  const border = ['top', 'left', 'bottom', 'right', 'insideH', 'insideV'].map((side) => `<w:${side} w:val="single" w:sz="4" w:color="BFBFBF" />`).join('')
  const grid = `<w:tblGrid>${dxa.map((value) => `<w:gridCol w:w="${value}" />`).join('')}</w:tblGrid>`
  const head = `<w:tr><w:trPr><w:tblHeader /></w:trPr>${headers.map((name, index) => cell(name, pcts[index] ?? 5000, true)).join('')}</w:tr>`
  const body = rows.map((row) => `<w:tr>${row.map((value, index) => cell(value, pcts[index] ?? 5000)).join('')}</w:tr>`).join('')
  return `<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct" /><w:tblBorders>${border}</w:tblBorders><w:tblCellMar><w:left w:w="100" w:type="dxa" /><w:right w:w="100" w:type="dxa" /></w:tblCellMar></w:tblPr>${grid}${head}${body}</w:tbl>`
}

const VERDICT: Record<string, string> = { confirmed: '确认', excluded: '排除', to_verify: '待核', pending: '待复核' }

const nodeName = (report: AnalysisReport, id: string): string => report.graph.nodes.find((node) => node.id === id)?.label ?? id

const formatMinutes = (iso: string | null | undefined): string => (iso ? iso.slice(0, 16).replace('T', ' ') : '')

async function docx(report: AnalysisReport): Promise<Blob> {
  const { default: JSZip } = await import('jszip')
  const { project } = report
  const body: string[] = [
    paragraph('风险分析报告', { bold: true, center: true, halfPoints: 32 }),
    paragraph(project.name, { center: true }),
    paragraph(`${project.procurement_mode} · 分析时间 ${formatMinutes(report.generated_at)}`, { center: true }),
    paragraph('记录单', { heading: true }),
    table(['经办人', '复核人', '日期', '投标人数', '材料份数', '风险等级'], [1300, 1300, 1600, 1200, 1200, 1400], [
      [
        report.record.operator,
        report.record.reviewer ?? '',
        report.record.date ? report.record.date.slice(0, 10) : '',
        `${report.summary.bidder_count} 家`,
        `${report.summary.document_count} 份`,
        report.grade,
      ],
    ]),
    paragraph('一、分析摘要', { heading: true }),
    ...report.summary.paragraphs.map((text) => paragraph(text)),
    paragraph('二、线索清单', { heading: true }),
  ]
  if (!report.issues.length) {
    body.push(
      paragraph(
        report.grade === '暂无法评级'
          ? '投标文件不全，没有可以互相比对的对象，这次暂无法评级。补齐材料重新分析之后，再出线索清单。'
          : '八项特征里已分析的都没有命中，没有形成关联组。',
      ),
    )
  }
  for (const [index, issue] of report.issues.entries()) {
    body.push(
      paragraph(`关联组${index + 1}：${issue.bidders.join(' 与 ')}（${issue.grade}，${VERDICT[issue.review_status]}）`, { bold: true }),
      paragraph(issue.conclusion),
    )
    body.push(
      table(
        ['序号', '线索', '特征', '线索等级', '下一步核实什么'],
        [600, 3400, 1300, 1100, 4600],
        issue.clues.map((clue, clueIndex) => [String(clueIndex + 1), clue.title, CATEGORY_NAME[clue.category], clue.grade, clue.next_step]),
      ),
    )
    const evidence = issue.clues.flatMap((clue) => clue.evidence_ids)
    body.push(paragraph(`证据编号：${evidence.join('、') || '无'}`))
  }
  body.push(paragraph('三、关联图谱', { heading: true }))
  const edges = report.graph.edges
  body.push(
    edges.length
      ? table(['甲方', '乙方', '特征', '线索数', '证据编号'], [2600, 2600, 1600, 900, 3700], edges.map((edge) => [nodeName(report, edge.source), nodeName(report, edge.target), CATEGORY_NAME[edge.category], String(edge.count), edge.evidence_ids.join('、')]))
      : paragraph('没有发现投标人之间的关联。'),
  )
  body.push(paragraph('四、未分析事项', { heading: true }))
  body.push(
    report.unanalysed.length
      ? table(['特征', '没有分析的原因'], [2200, 10400], report.unanalysed.map((item) => [CATEGORY_NAME[item.category], item.reason]))
      : paragraph('八项特征都已分析。'),
  )
  body.push(paragraph('复核记录', { heading: true }))
  body.push(
    report.reviews.length
      ? table(['时间', '复核人', '结论', '理由'], [2400, 1600, 1200, 7400], report.reviews.map((log) => [formatMinutes(log.at), log.reviewer, VERDICT[log.verdict], log.note || '—']))
      : paragraph('关联组还没有复核。'),
  )
  body.push(paragraph(DISCLAIMER))

  const document = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>${body.join('')}<w:sectPr><w:pgSz w:w="11906" w:h="16838" /><w:pgMar w:top="1440" w:right="1247" w:bottom="1440" w:left="1247" w:header="720" w:footer="720" /></w:sectPr></w:body></w:document>`
  const styles = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:eastAsia="宋体" w:hAnsi="Calibri" /><w:sz w:val="21" /></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:line="360" w:lineRule="auto" /></w:pPr></w:pPrDefault></w:docDefaults></w:styles>`

  const zip = new JSZip()
  zip.file(
    '[Content_Types].xml',
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml" /><Default Extension="xml" ContentType="application/xml" /><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml" /><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml" /></Types>',
  )
  zip.file(
    '_rels/.rels',
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml" /></Relationships>',
  )
  zip.file(
    'word/_rels/document.xml.rels',
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml" /></Relationships>',
  )
  zip.file('word/document.xml', document)
  zip.file('word/styles.xml', styles)
  return zip.generateAsync({ type: 'blob', mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' })
}

/* ---------------------------------- Excel ---------------------------------- */

/** 列号转字母：0 → A，12 → M。给筛选范围用 */
const colLetter = (index: number): string => {
  let rest = index
  let out = ''
  while (rest >= 0) {
    out = String.fromCharCode(65 + (rest % 26)) + out
    rest = Math.floor(rest / 26) - 1
  }
  return out
}

async function xlsx(report: AnalysisReport): Promise<Blob> {
  const { Workbook } = await import('exceljs')
  const book = new Workbook()
  const sheet = (name: string, rows: unknown[][], widths: number[]) => {
    const ws = book.addWorksheet(name)
    ws.columns = widths.map((width) => ({ width }))
    ws.addRows(rows)
    return ws
  }

  sheet('分析摘要', [
    ['项目', report.project.name],
    ['采购方式', report.project.procurement_mode],
    ['分析时间', formatMinutes(report.generated_at)],
    ['风险等级', report.grade],
    ['投标人数', report.summary.bidder_count],
    ['材料份数', report.summary.document_count],
    ['关联组', report.summary.group_count],
    ['线索', report.summary.clue_count],
    ['已排除的相似', report.summary.excluded_count],
    ['已分析特征', `${reportTraits(report)}/8 项`],
    ['经办人', report.record.operator],
    ['复核人', report.record.reviewer ?? ''],
    ['日期', report.record.date ? report.record.date.slice(0, 10) : ''],
    [],
    ...report.summary.paragraphs.map((text) => [text]),
    [],
    [DISCLAIMER],
  ], [18, 96])

  const issueRows: unknown[][] = [
    ['关联组', '投标人', '风险等级', '复核', '线索', '特征', '规则等级', '模型意见', '线索等级', '事实', '推断', '下一步核实什么', '证据编号'],
  ]
  for (const [index, issue] of report.issues.entries()) {
    for (const clue of issue.clues) {
      issueRows.push([
        index + 1,
        issue.bidders.join(' 与 '),
        issue.grade,
        VERDICT[issue.review_status],
        clue.title,
        CATEGORY_NAME[clue.category],
        clue.rule_grade,
        clue.model_opinion ?? '没有送模型',
        clue.grade,
        clue.fact,
        clue.inference,
        clue.next_step,
        clue.evidence_ids.join('、'),
      ])
    }
  }
  const issueSheet = sheet('线索清单', issueRows, [8, 34, 12, 10, 36, 14, 12, 12, 12, 50, 50, 46, 18])
  if (issueRows.length > 1) issueSheet.autoFilter = `A1:${colLetter(12)}${issueRows.length}`

  sheet('关联图谱', [
    ['甲方', '乙方', '特征', '线索数', '证据编号'],
    ...(report.graph.edges.length
      ? report.graph.edges.map((edge) => [nodeName(report, edge.source), nodeName(report, edge.target), CATEGORY_NAME[edge.category], edge.count, edge.evidence_ids.join('、')])
      : [['—', '—', '没有发现投标人之间的关联', 0, '—']]),
  ], [34, 34, 14, 10, 30])

  sheet('未分析事项', [
    ['特征', '没有分析的原因'],
    ...(report.unanalysed.length
      ? report.unanalysed.map((item) => [CATEGORY_NAME[item.category], item.reason])
      : [['—', '八项特征都已分析']]),
  ], [18, 80])

  sheet('复核记录', [
    ['时间', '复核人', '结论', '理由'],
    ...(report.reviews.length
      ? report.reviews.map((log) => [formatMinutes(log.at), log.reviewer, VERDICT[log.verdict], log.note])
      : [['—', '—', '—', '关联组还没有复核']]),
  ], [18, 14, 10, 60])

  const buffer = await book.xlsx.writeBuffer()
  return new Blob([buffer], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
}

/** 导出。Word 是成稿的风险分析报告，Excel 是线索清单；浏览器端不伪装支持 PDF。 */
export async function exportReportFile(report: AnalysisReport, format: ReportFormat): Promise<void> {
  if (format === 'xlsx') {
    save(await xlsx(report), `${fileStem(report.project.name)}-线索清单.xlsx`)
    return
  }
  if (format === 'pdf') {
    throw new Error('当前数据源不支持浏览器生成 PDF，请使用服务端 PDF 导出或浏览器打印。')
  }
  save(await docx(report), `${fileStem(report.project.name)}-风险分析报告.docx`)
}
