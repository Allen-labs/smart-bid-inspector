/**
 * 阅读器的渲染逻辑：PDF 按页渲染并按证据坐标高亮，Word 渲染全文并定位到段落，Excel / CSV / 文本直接看。
 *
 * 弹窗版（DocumentViewer.vue）与内嵌版（DocumentPane.vue）共用这一份，两边只差外壳。
 * 组件只认 props，这里把“取字节 → 渲染 → 定位”做完，状态与操作都返回给外壳。
 */
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue'

import { ApiError, errorText, parseError } from '@/lib/api'
import { extensionOf, fileKind } from '@/lib/format'
import { documentsApi } from '@/lib/api/project'

import type { PDFDocumentProxy, PDFPageProxy, PageViewport, RenderTask } from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'

export type Kind = 'pdf' | 'docx' | 'xlsx' | 'csv' | 'text' | 'unsupported'
export type RenderStatus = 'idle' | 'loading' | 'ready' | 'error'
export type Box = [number, number, number, number]

export interface DocumentRenderProps {
  documentId: string | null
  /**
   * 原件地址。不传时按材料编号走 /api/documents/{id}/file；
   * 知识库的条目原件在 /api/kb/documents/{id}/file 与 /api/knowledge/items/{id}/file，
   * 由调用方直接把地址传进来，阅读器不必知道是哪一类东西。
   */
  url?: string | null
  fileName?: string | null
  mime?: string | null
  /** 打开后跳到的页码（PDF），不传从第 1 页开始 */
  page?: number | null
  /** PDF 坐标 [x0,y0,x1,y1]；null 或全 0 不高亮 */
  bbox?: Box | null
  /** 证据摘录：Word 没有页码，靠它在全文里定位到段落 */
  quote?: string | null
  /** 高亮色，任意 CSS 颜色；默认主色 */
  highlightColor?: string | null
  /** bbox 的 y 轴方向，默认左下原点（PDF 原生坐标） */
  bboxOrigin?: 'bottom-left' | 'top-left'
}

export interface SheetView {
  name: string
  rows: string[][]
  truncated: boolean
}

/** Word 里定位摘录的结果：有没有找到、落在第几段 */
export interface DocxLocation {
  found: boolean
  index: number
  total: number
}

export const MAX_ROWS = 2000
export const MAX_COLUMNS = 200
export const ZOOMS = [1, 1.5, 2]

export function useDocumentRender(props: DocumentRenderProps, options: { enabled: () => boolean }) {
  const status = ref<RenderStatus>('idle')
  const failure = ref<{ title: string; hint: string } | null>(null)
  const rendering = ref(false)

  // PDF
  const pdfDoc = shallowRef<PDFDocumentProxy | null>(null)
  const pageCount = ref(0)
  const currentPage = ref(1)
  const pageInput = ref('1')
  const scale = ref(1)
  const pageBox = ref<{ width: number; height: number } | null>(null)
  const highlight = ref<{ left: number; top: number; width: number; height: number } | null>(null)
  const canvasRef = ref<HTMLCanvasElement | null>(null)
  const highlightRef = ref<HTMLDivElement | null>(null)
  let renderTask: RenderTask | null = null
  let renderDone: Promise<unknown> | null = null
  let renderSeq = 0
  let pageProxy: PDFPageProxy | null = null
  let viewport: PageViewport | null = null

  // Word / 表格 / 文本
  const docxRef = ref<HTMLDivElement | null>(null)
  const docxLocation = ref<DocxLocation | null>(null)
  const sheets = ref<SheetView[]>([])
  const activeSheet = ref(0)
  const textContent = ref('')

  let loadToken = 0
  let controller: AbortController | null = null

  const kind = computed<Kind>(() => {
    const extension = extensionOf(props.fileName ?? '')
    const mime = (props.mime ?? '').toLowerCase()
    if (extension === '.pdf' || mime === 'application/pdf') return 'pdf'
    if (extension === '.docx' || mime.includes('wordprocessingml')) return 'docx'
    if (extension === '.xlsx' || extension === '.xls' || mime.includes('spreadsheetml') || mime.includes('ms-excel')) return 'xlsx'
    if (extension === '.csv' || mime === 'text/csv') return 'csv'
    if (
      extension === '.txt' ||
      extension === '.md' ||
      // 网页与 JSON 按纯文本渲染：看得见内容，不执行任何脚本
      extension === '.html' ||
      extension === '.htm' ||
      extension === '.json' ||
      mime === 'text/plain' ||
      mime === 'text/markdown' ||
      mime === 'text/html' ||
      mime === 'application/json'
    ) {
      return 'text'
    }
    return 'unsupported'
  })

  const kindLabel = computed(() => fileKind(props.fileName ?? '').label)
  const fileUrl = computed(() => props.url?.trim() || (props.documentId ? documentsApi.fileUrl(props.documentId) : ''))
  const canHighlight = computed(() => kind.value === 'pdf' && hasArea(props.bbox) && typeof props.page === 'number')

  const highlightStyle = computed(() => {
    const box = highlight.value
    if (!box) return {}
    const color = props.highlightColor?.trim() || 'var(--primary)'
    return {
      left: `${box.left}px`,
      top: `${box.top}px`,
      width: `${box.width}px`,
      height: `${box.height}px`,
      borderColor: color,
      backgroundColor: `color-mix(in srgb, ${color} 18%, transparent)`,
    }
  })

  const currentSheet = computed<SheetView | null>(() => sheets.value[activeSheet.value] ?? null)

  const grid = computed(() => {
    const sheet = currentSheet.value
    if (!sheet) return { header: [] as string[], body: [] as string[][], columns: 0 }
    const columns = Math.min(
      MAX_COLUMNS,
      sheet.rows.reduce((max, row) => Math.max(max, row.length), 0),
    )
    const pad = (row: string[]) => Array.from({ length: columns }, (_, index) => row[index] ?? '')
    const [first, ...rest] = sheet.rows
    return { header: pad(first ?? []), body: rest.map(pad), columns }
  })

  function hasArea(box: Box | null | undefined): box is Box {
    return (
      !!box &&
      box.length === 4 &&
      box.every((value) => Number.isFinite(value)) &&
      (Math.abs(box[2] - box[0]) > 0.5 || Math.abs(box[3] - box[1]) > 0.5)
    )
  }

  function clampPage(page: number, total: number): number {
    if (!Number.isFinite(page)) return 1
    return Math.min(Math.max(Math.trunc(page), 1), Math.max(total, 1))
  }

  function isCancel(reason: unknown): boolean {
    const name = reason instanceof Error ? reason.name : ''
    return name.includes('Cancel') || name.includes('Abort')
  }

  function describe(reason: unknown): { title: string; hint: string } {
    if (reason instanceof TypeError) {
      return { title: '连不上后端服务', hint: '请确认慧眼识标已经启动，然后点“重试”。' }
    }
    if (reason instanceof ApiError) {
      return {
        title: errorText(reason),
        hint: reason.status === 404 ? '这份材料可能已经被删除。' : '可以点“重试”，或者下载原文件用本地软件打开。',
      }
    }
    const message = reason instanceof Error ? reason.message : String(reason)
    return {
      title: `文件打不开：${message}`,
      hint: '文件可能已损坏，或者实际格式与扩展名不一致。可以下载原文件用本地软件打开。',
    }
  }

  function fail(reason: unknown) {
    if (isCancel(reason)) return
    status.value = 'error'
    failure.value = describe(reason)
  }

  function cancelRender() {
    if (!renderTask) return
    try {
      renderTask.cancel()
    } catch {
      // 任务已经结束
    }
    renderTask = null
  }

  function teardown() {
    controller?.abort()
    controller = null
    renderSeq += 1
    cancelRender()
    renderDone = null
    const doc = pdfDoc.value
    pdfDoc.value = null
    if (doc) void doc.loadingTask.destroy().catch(() => undefined)
    pageProxy = null
    viewport = null
    pageCount.value = 0
    pageBox.value = null
    highlight.value = null
    sheets.value = []
    activeSheet.value = 0
    textContent.value = ''
    docxLocation.value = null
    if (docxRef.value) docxRef.value.innerHTML = ''
    rendering.value = false
  }

  async function load() {
    const token = ++loadToken
    teardown()
    failure.value = null
    if (!fileUrl.value) {
      status.value = 'idle'
      return
    }
    if (kind.value === 'unsupported') {
      status.value = 'error'
      const extension = extensionOf(props.fileName ?? '') || props.mime || '这种'
      failure.value = {
        title: `暂不支持在线预览 ${extension} 文件`,
        hint: '在线阅读支持 PDF、Word（.docx）、Excel（.xlsx / .xls）、CSV、纯文本（.txt / .md）、网页（.html）与 JSON。请下载原文件，用对应的软件打开。',
      }
      return
    }

    status.value = 'loading'
    controller = new AbortController()
    try {
      const response = await fetch(fileUrl.value, { signal: controller.signal })
      if (!response.ok) throw await parseError(response)
      const buffer = await response.arrayBuffer()
      if (token !== loadToken) return

      if (kind.value === 'pdf') await loadPdf(buffer, token)
      else if (kind.value === 'docx') await loadDocx(buffer, token)
      else if (kind.value === 'xlsx') await loadWorkbook(buffer, token)
      else if (kind.value === 'csv') loadDelimited(decodeText(buffer))
      else textContent.value = decodeText(buffer)

      if (token === loadToken) status.value = 'ready'
    } catch (reason) {
      if (token !== loadToken || isCancel(reason)) return
      fail(reason)
    }
  }

  async function loadPdf(buffer: ArrayBuffer, token: number) {
    const pdfjs = await import('pdfjs-dist')
    pdfjs.GlobalWorkerOptions.workerSrc = workerUrl
    const doc = await pdfjs.getDocument({ data: new Uint8Array(buffer) }).promise
    if (token !== loadToken) {
      void doc.loadingTask.destroy().catch(() => undefined)
      return
    }
    pdfDoc.value = doc
    pageCount.value = doc.numPages
    currentPage.value = clampPage(props.page ?? 1, doc.numPages)
    pageInput.value = String(currentPage.value)
    // 先让模板把 canvas 挂上，再渲染
    status.value = 'ready'
    await nextTick()
    await renderPage(token)
  }

  async function renderPage(token = loadToken) {
    const doc = pdfDoc.value
    if (!doc) return
    const seq = ++renderSeq
    // 同一块 canvas 上不能同时跑两个渲染任务：先取消上一次，并等它真正结束
    cancelRender()
    if (renderDone) await renderDone.catch(() => undefined)
    if (seq !== renderSeq || token !== loadToken) return
    if (!canvasRef.value) await nextTick()
    const canvas = canvasRef.value
    if (!canvas || seq !== renderSeq || token !== loadToken) return

    rendering.value = true
    try {
      const page = await doc.getPage(clampPage(currentPage.value, doc.numPages))
      if (seq !== renderSeq || token !== loadToken) return
      const nextViewport = page.getViewport({ scale: scale.value })
      const ratio = Math.min(window.devicePixelRatio || 1, 2)
      canvas.width = Math.floor(nextViewport.width * ratio)
      canvas.height = Math.floor(nextViewport.height * ratio)
      canvas.style.width = `${Math.floor(nextViewport.width)}px`
      canvas.style.height = `${Math.floor(nextViewport.height)}px`

      const task = page.render({
        canvas,
        viewport: nextViewport,
        transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0],
      })
      renderTask = task
      renderDone = task.promise
      try {
        await task.promise
      } catch (reason) {
        if (isCancel(reason)) return
        throw reason
      } finally {
        if (renderTask === task) renderTask = null
      }

      if (seq !== renderSeq || token !== loadToken) return
      pageProxy = page
      viewport = nextViewport
      pageBox.value = { width: Math.floor(nextViewport.width), height: Math.floor(nextViewport.height) }
      updateHighlight()
      if (highlight.value) {
        await nextTick()
        highlightRef.value?.scrollIntoView({ block: 'center', inline: 'nearest' })
      }
    } finally {
      if (seq === renderSeq) rendering.value = false
    }
  }

  /** 把证据坐标换成屏幕坐标：PDF 坐标（左下原点）→ 当前缩放下的 CSS 像素。 */
  function updateHighlight() {
    const box = props.bbox
    if (!viewport || !pageProxy || !canHighlight.value || currentPage.value !== props.page) {
      highlight.value = null
      return
    }
    let [x0, y0, x1, y1] = box as Box
    if (props.bboxOrigin === 'top-left') {
      const height = pageProxy.view[3] - pageProxy.view[1]
      ;[y0, y1] = [height - y0, height - y1]
    }
    const [left, top] = viewport.convertToViewportPoint(x0, y0) as [number, number]
    const [right, bottom] = viewport.convertToViewportPoint(x1, y1) as [number, number]
    highlight.value = {
      left: Math.min(left, right),
      top: Math.min(top, bottom),
      width: Math.abs(right - left),
      height: Math.abs(bottom - top),
    }
  }

  async function loadDocx(buffer: ArrayBuffer, token: number) {
    const { renderAsync } = await import('docx-preview')
    await nextTick()
    const container = docxRef.value
    if (!container) throw new Error('预览容器没有准备好')
    await renderAsync(buffer, container, undefined, {
      className: 'docx',
      inWrapper: true,
      breakPages: true,
      useBase64URL: true,
    })
    if (token !== loadToken) return
    locateQuote()
  }

  /** 比较用的文本：去掉空白，摘录与渲染结果里的换行、缩进不算差异。 */
  function squash(text: string): string {
    return text.replace(/\s+/g, '')
  }

  /**
   * Word 没有页码：把摘录放到全文里找，找到就滚到那一段并标出来。
   * 先找整段包含摘录的最小块；找不到再退一步，用摘录开头的一段字找最接近的块。
   */
  function locateQuote() {
    const container = docxRef.value
    const quote = squash(props.quote ?? '')
    for (const previous of container?.querySelectorAll('.docx-hit') ?? []) previous.classList.remove('docx-hit')
    if (!container) return
    const blocks = Array.from(container.querySelectorAll<HTMLElement>('p, li, td, th, h1, h2, h3, h4, h5, h6'))
    if (!blocks.length) {
      docxLocation.value = null
      return
    }
    if (!quote) {
      docxLocation.value = { found: false, index: 0, total: blocks.length }
      return
    }
    let hit: HTMLElement | null = null
    let hitLength = Number.POSITIVE_INFINITY
    for (const block of blocks) {
      const text = squash(block.textContent ?? '')
      if (text.includes(quote) && text.length < hitLength) {
        hit = block
        hitLength = text.length
      }
    }
    if (!hit) {
      const head = quote.slice(0, 12)
      if (head.length >= 4) {
        for (const block of blocks) {
          if (squash(block.textContent ?? '').includes(head)) {
            hit = block
            break
          }
        }
      }
    }
    const index = hit ? blocks.indexOf(hit) + 1 : 0
    docxLocation.value = { found: Boolean(hit), index, total: blocks.length }
    if (hit) {
      hit.classList.add('docx-hit')
      hit.scrollIntoView({ block: 'center', inline: 'nearest' })
    }
  }

  async function loadWorkbook(buffer: ArrayBuffer, token: number) {
    const { Workbook } = await import('exceljs')
    const book = new Workbook()
    await book.xlsx.load(buffer)
    const list: SheetView[] = []
    for (const sheet of book.worksheets) {
      const rows: unknown[][] = []
      sheet.eachRow({ includeEmpty: true }, (row) => {
        const cells = Array.from({ length: sheet.columnCount }, (_, index) => row.getCell(index + 1).text)
        rows.push(cells)
      })
      list.push(toSheetView(sheet.name, rows))
    }
    if (token !== loadToken) return
    if (!list.length) throw new Error('工作簿里没有工作表')
    sheets.value = list
    activeSheet.value = 0
  }

  function loadDelimited(text: string) {
    const rows = parseDelimited(text)
    sheets.value = [toSheetView('CSV', rows)]
    activeSheet.value = 0
  }

  function toSheetView(name: string, rows: unknown[][]): SheetView {
    const cleaned = rows
      .map((row) => row.map((cell) => (cell === null || cell === undefined ? '' : String(cell))))
      .filter((row) => row.some((cell) => cell.trim() !== ''))
    const truncated = cleaned.length > MAX_ROWS || cleaned.some((row) => row.length > MAX_COLUMNS)
    return {
      name,
      rows: cleaned.slice(0, MAX_ROWS).map((row) => row.slice(0, MAX_COLUMNS)),
      truncated,
    }
  }

  /** CSV：支持引号内换行、"" 转义；分隔符按表头猜（逗号 / 制表符 / 分号）。 */
  function parseDelimited(text: string): string[][] {
    const source = text.replace(/^\uFEFF/, '')
    const firstLine = source.slice(0, source.indexOf('\n') + 1 || source.length)
    const delimiter = firstLine.includes('\t') && !firstLine.includes(',') ? '\t' : firstLine.includes(';') && !firstLine.includes(',') ? ';' : ','

    const rows: string[][] = []
    let row: string[] = []
    let field = ''
    let quoted = false
    for (let index = 0; index < source.length; index += 1) {
      const char = source[index]
      if (quoted) {
        if (char !== '"') field += char
        else if (source[index + 1] === '"') {
          field += '"'
          index += 1
        } else quoted = false
      } else if (char === '"') quoted = true
      else if (char === delimiter) {
        row.push(field)
        field = ''
      } else if (char === '\n') {
        row.push(field)
        rows.push(row)
        row = []
        field = ''
      } else if (char !== '\r') field += char
    }
    if (field !== '' || row.length) {
      row.push(field)
      rows.push(row)
    }
    return rows
  }

  /** 优先按 UTF-8 解码；失败（多半是 GBK 导出的 CSV）退回 GBK。 */
  function decodeText(buffer: ArrayBuffer): string {
    try {
      return new TextDecoder('utf-8', { fatal: true }).decode(buffer)
    } catch {
      try {
        return new TextDecoder('gbk').decode(buffer)
      } catch {
        return new TextDecoder().decode(buffer)
      }
    }
  }

  function goToPage(page: number) {
    if (status.value !== 'ready' || kind.value !== 'pdf') return
    const next = clampPage(page, pageCount.value)
    if (next === currentPage.value) return
    currentPage.value = next
    pageInput.value = String(next)
    void renderPage().catch(fail)
  }

  function submitPage() {
    const value = Number(pageInput.value)
    if (Number.isFinite(value) && value >= 1) goToPage(value)
    else pageInput.value = String(currentPage.value)
  }

  function setScale(next: number) {
    if (next === scale.value || status.value !== 'ready') return
    scale.value = next
    void renderPage().catch(fail)
  }

  watch(
    () => [options.enabled(), props.documentId, props.url] as const,
    ([active, id]) => {
      if (active && (id || fileUrl.value)) void load()
      else {
        loadToken += 1
        teardown()
        status.value = 'idle'
        failure.value = null
      }
    },
    { immediate: true },
  )

  // 同一份材料换了定位（点了另一条证据）：只翻页，不重新下载
  watch(
    () => [props.page, JSON.stringify(props.bbox ?? null), props.quote] as const,
    () => {
      if (!options.enabled() || status.value !== 'ready') return
      if (kind.value === 'pdf') {
        const wanted = clampPage(props.page ?? currentPage.value, pageCount.value)
        if (wanted !== currentPage.value) {
          currentPage.value = wanted
          pageInput.value = String(wanted)
          void renderPage().catch(fail)
        } else {
          updateHighlight()
        }
      } else if (kind.value === 'docx') {
        locateQuote()
      }
    },
  )

  onBeforeUnmount(() => {
    loadToken += 1
    teardown()
  })

  /*
   * 容器用函数式引用绑定（模板里写 :ref="bindDocx"），不用 ref="docxRef" 这种字符串引用。
   * 原因有两条，都是踩过的：
   * 1. 字符串引用在类型检查眼里不算“使用”这个变量，解构出来的 docxRef 会被报成未使用，
   *    一旦照提示删掉，预览就静默失效（PDF 与 Word 都打不开，而门禁全绿）。
   * 2. 生产构建下 setup 不返回绑定表，字符串引用找不到对应的 ref，同样绑不上。
   * 函数式引用是显式调用，类型检查认得，两种构建模式下都成立。
   */
  function bindCanvas(element: unknown) {
    canvasRef.value = (element as HTMLCanvasElement | null) ?? null
  }
  function bindHighlight(element: unknown) {
    highlightRef.value = (element as HTMLDivElement | null) ?? null
  }
  function bindDocx(element: unknown) {
    docxRef.value = (element as HTMLDivElement | null) ?? null
  }

  return {
    status,
    failure,
    rendering,
    kind,
    kindLabel,
    fileUrl,
    canHighlight,
    highlight,
    highlightStyle,
    pageCount,
    currentPage,
    pageInput,
    scale,
    pageBox,
    canvasRef,
    highlightRef,
    docxRef,
    bindCanvas,
    bindHighlight,
    bindDocx,
    docxLocation,
    sheets,
    activeSheet,
    currentSheet,
    grid,
    textContent,
    load,
    goToPage,
    submitPage,
    setScale,
  }
}
