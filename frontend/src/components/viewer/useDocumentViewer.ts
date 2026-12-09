/**
 * 在线阅读器的全局状态。
 *
 * 组件本身（DocumentViewer.vue）只认 props，各接入点（项目页的 DocumentViewerHost、响应对照的 MatrixPanel 等）都通过这里共享同一份
 * “正在看哪份材料、看哪一页、高亮哪一块”。做成模块级单例的原因：DocumentTable 会被嵌在 BidderCard 里，
 * 事件不一定能一路冒到页面；状态放在这里，表格点标题时直接开，页面里挂一个 <DocumentViewer> 即可。
 */
import { ref, shallowRef } from 'vue'

export interface ViewerTarget {
  /** 后端材料 id，对应 GET /api/documents/{id}/file */
  documentId: string
  /**
   * 原件地址：材料以外的原件（知识库条目、知识文档）把自己的取文件地址传进来。
   * 不传就按材料编号拼。
   */
  url?: string | null
  /** 弹层标题 */
  title: string
  /** 原始文件名，用来判断格式（.pdf / .docx / .xlsx / .csv / .txt / .md） */
  fileName: string
  mime?: string | null
  /** 打开后要跳到的页码（PDF）；不传则从第 1 页开始 */
  page?: number | null
  /** PDF 坐标 [x0,y0,x1,y1]；null 或全 0 表示没有可用的坐标 */
  bbox?: [number, number, number, number] | null
  /** 证据摘录：没有坐标时显示出来，方便对照 */
  quote?: string | null
  /** 高亮色，默认主色 */
  highlightColor?: string | null
}

const open = ref(false)
const target = shallowRef<ViewerTarget | null>(null)

function same(a: ViewerTarget | null, b: ViewerTarget): boolean {
  return (
    a !== null &&
    a.documentId === b.documentId &&
    a.url === b.url &&
    a.page === b.page &&
    a.highlightColor === b.highlightColor &&
    JSON.stringify(a.bbox) === JSON.stringify(b.bbox)
  )
}

export function useDocumentViewer() {
  /** 打开阅读器；同一份材料、同样的定位重复调用不会重新加载。 */
  function show(next: ViewerTarget) {
    if (open.value && same(target.value, next)) return
    target.value = { ...next }
    open.value = true
  }

  function close() {
    open.value = false
  }

  return { open, target, show, close }
}
