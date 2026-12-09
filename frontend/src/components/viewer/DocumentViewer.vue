<script setup lang="ts">
/**
 * 弹窗版在线阅读器：渲染逻辑在 useDocumentRender，这里只负责弹层、工具条与键盘。
 *
 * 契约（props / 事件）
 *   open            boolean            弹层是否打开，配合 v-model:open 使用
 *   documentId      string | null      材料 id；打开时用它取 GET /api/documents/{id}/file 的字节
 *   title           string?            弹层标题
 *   fileName        string?            原始文件名，用来判断格式（优先于 mime）
 *   mime            string?            后端记录的 MIME，扩展名认不出时兜底
 *   page            number?            打开后跳到的页码（PDF），不传从第 1 页开始
 *   bbox            [x0,y0,x1,y1]?     PDF 坐标（左下原点，见 bboxOrigin）；null 或全 0 不高亮
 *   quote           string?            证据摘录，没有坐标时显示出来方便对照
 *   highlightColor  string?            高亮色，任意 CSS 颜色；默认主色
 *   bboxOrigin      'bottom-left'|'top-left'  bbox 的 y 轴方向，默认 'bottom-left'（PDF 原生坐标）
 *   update:open     (value: boolean)   关闭（Esc、右上角按钮、遮罩）时发出
 *
 * 键盘：Esc 关闭（由 Dialog 处理）；PDF 下左右方向键翻页，焦点在输入框里时不拦截。
 */
import { ChevronLeft, ChevronRight, Download, FileWarning, LoaderCircle, RefreshCw, X } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted } from 'vue'

import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { MAX_COLUMNS, MAX_ROWS, ZOOMS, useDocumentRender } from '@/components/viewer/useDocumentRender'

const props = withDefaults(
  defineProps<{
    documentId: string | null
    /** 原件地址；不传按材料编号拼 /api/documents/{id}/file */
    url?: string | null
    title?: string | null
    fileName?: string | null
    mime?: string | null
    page?: number | null
    bbox?: [number, number, number, number] | null
    quote?: string | null
    highlightColor?: string | null
    bboxOrigin?: 'bottom-left' | 'top-left'
  }>(),
  { bboxOrigin: 'bottom-left' },
)
const open = defineModel<boolean>('open', { default: false })

const {
  status,
  failure,
  rendering,
  kind,
  kindLabel,
  fileUrl,
  highlight,
  highlightStyle,
  pageCount,
  currentPage,
  pageInput,
  scale,
  pageBox,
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
  bindCanvas,
  bindHighlight,
  bindDocx,
} = useDocumentRender(props, { enabled: () => open.value })

const heading = computed(() => props.title?.trim() || props.fileName?.trim() || '在线阅读')

function onKeydown(event: KeyboardEvent) {
  if (!open.value || status.value !== 'ready' || kind.value !== 'pdf') return
  const target = event.target as HTMLElement | null
  const tag = target?.tagName
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target?.isContentEditable) return
  if (event.key === 'ArrowLeft') {
    event.preventDefault()
    goToPage(currentPage.value - 1)
  } else if (event.key === 'ArrowRight') {
    event.preventDefault()
    goToPage(currentPage.value + 1)
  }
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent
      :show-close-button="false"
      class="flex h-[min(88vh,900px)] w-full max-w-[calc(100%-2rem)] flex-col gap-0 overflow-hidden p-0 sm:max-w-[min(1120px,calc(100vw-2rem))]"
    >
      <header class="flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-border px-4 py-3">
        <div class="min-w-0 flex-1">
          <DialogTitle class="truncate text-base leading-[1.3] font-semibold text-foreground" :title="heading">
            {{ heading }}
          </DialogTitle>
          <DialogDescription class="mt-1 truncate text-xs text-muted-foreground" :title="fileName ?? ''">
            {{ fileName || '未命名文件' }} · {{ kindLabel }}
            <template v-if="kind === 'pdf' && pageCount"> · 共 {{ pageCount }} 页</template>
            <template v-if="kind === 'docx'"> · Word 文档没有页码</template>
          </DialogDescription>
        </div>

        <!-- PDF 工具条：翻页、跳页、缩放 -->
        <div v-if="kind === 'pdf' && status === 'ready'" class="flex flex-wrap items-center gap-1">
          <Button variant="outline" size="icon-sm" aria-label="上一页" :disabled="currentPage <= 1 || rendering" @click="goToPage(currentPage - 1)">
            <ChevronLeft :size="16" :stroke-width="1.75" />
          </Button>
          <input
            v-model="pageInput"
            type="number"
            inputmode="numeric"
            min="1"
            :max="pageCount || 1"
            aria-label="页码"
            class="h-7 w-16 rounded-md border border-input bg-transparent px-2 text-center text-[13px] tabular-nums outline-none focus-visible:outline-2 focus-visible:outline-ring"
            @keydown.enter.prevent="submitPage"
            @change="submitPage"
          />
          <span class="px-1 text-[13px] tabular-nums text-muted-foreground">/ {{ pageCount }}</span>
          <Button variant="outline" size="icon-sm" aria-label="下一页" :disabled="currentPage >= pageCount || rendering" @click="goToPage(currentPage + 1)">
            <ChevronRight :size="16" :stroke-width="1.75" />
          </Button>
          <div class="ml-2 flex items-center rounded-md border border-border" role="group" aria-label="缩放">
            <button
              v-for="zoom in ZOOMS"
              :key="zoom"
              type="button"
              class="h-7 px-2 text-[13px] tabular-nums transition-colors duration-100 first:rounded-l-md last:rounded-r-md"
              :class="scale === zoom ? 'bg-primary-soft text-primary' : 'text-muted-foreground hover:bg-muted hover:text-foreground'"
              :aria-pressed="scale === zoom"
              :aria-label="`缩放到 ${Math.round(zoom * 100)}%`"
              @click="setScale(zoom)"
            >
              {{ Math.round(zoom * 100) }}%
            </button>
          </div>
        </div>

        <a
          v-if="fileUrl"
          :href="fileUrl"
          download
          class="inline-flex h-7 items-center gap-1 rounded-md border border-border px-2 text-[13px] text-muted-foreground transition-colors duration-100 hover:bg-muted hover:text-foreground"
          aria-label="下载原文件"
        >
          <Download :size="16" :stroke-width="1.75" />
          下载原文件
        </a>
        <Button variant="ghost" size="icon-sm" aria-label="关闭阅读器" @click="open = false">
          <X :size="16" :stroke-width="1.75" />
        </Button>
      </header>

      <div class="relative min-h-0 flex-1 overflow-auto bg-background">
        <!-- 内容层始终挂载：加载完成后容器必须已经在 DOM 里 -->
        <div v-show="status === 'ready'" class="min-h-full">
          <!-- PDF：canvas + 坐标高亮 -->
          <div v-if="kind === 'pdf'" class="flex justify-center p-4">
            <div class="relative w-fit border border-border bg-card shadow-card" :style="pageBox ? { width: `${pageBox.width}px`, height: `${pageBox.height}px` } : undefined">
              <canvas :ref="bindCanvas" class="block" aria-label="PDF 页面"></canvas>
              <div
                v-if="highlight"
                :ref="bindHighlight"
                class="pointer-events-none absolute rounded-[2px] border-2"
                :style="highlightStyle"
                aria-hidden="true"
              />
            </div>
          </div>

          <!-- Word -->
          <div v-else-if="kind === 'docx'">
            <p class="border-b border-border bg-card px-4 py-2 text-xs text-muted-foreground">
              Word 文档没有页码，无法按页定位。
              <template v-if="docxLocation?.found">已定位到第 {{ docxLocation.index }} 段（共 {{ docxLocation.total }} 段）。</template>
              <template v-else>下面是全文，可按 Ctrl+F 搜索摘录原文。</template>
              <span v-if="quote" class="text-foreground">摘录：{{ quote }}</span>
            </p>
            <div :ref="bindDocx" class="docx-host p-4"></div>
          </div>

          <!-- Excel / CSV -->
          <div v-else-if="kind === 'xlsx' || kind === 'csv'" class="flex h-full flex-col p-4">
            <div v-if="sheets.length > 1" class="mb-2 flex flex-wrap gap-1" role="tablist" aria-label="工作表">
              <button
                v-for="(sheet, index) in sheets"
                :key="sheet.name"
                type="button"
                role="tab"
                :aria-selected="index === activeSheet"
                class="h-7 rounded-md border px-2.5 text-[13px] transition-colors duration-100"
                :class="index === activeSheet ? 'border-primary/40 bg-primary-soft text-primary' : 'border-border text-muted-foreground hover:bg-muted hover:text-foreground'"
                @click="activeSheet = index"
              >
                {{ sheet.name }}
              </button>
            </div>
            <p v-if="!currentSheet || !currentSheet.rows.length" class="text-sm text-muted-foreground">这个工作表是空的。</p>
            <div v-else class="min-h-0 flex-1 overflow-auto rounded-lg border border-border bg-card">
              <table class="border-collapse text-[13px]">
                <thead class="sticky top-0 z-20 bg-secondary">
                  <tr>
                    <th scope="col" class="sticky left-0 z-30 border-b border-r border-border bg-secondary px-2 py-1.5 text-right font-normal text-muted-foreground">#</th>
                    <th
                      v-for="(cell, index) in grid.header"
                      :key="index"
                      scope="col"
                      class="border-b border-r border-border px-3 py-1.5 text-left font-medium whitespace-nowrap text-foreground"
                    >
                      {{ cell || ' ' }}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="(row, rowIndex) in grid.body" :key="rowIndex" class="hover:bg-secondary/60">
                    <td class="sticky left-0 z-10 border-b border-r border-border bg-card px-2 py-1 text-right tabular-nums text-muted-foreground">
                      {{ rowIndex + 1 }}
                    </td>
                    <td
                      v-for="(cell, cellIndex) in row"
                      :key="cellIndex"
                      class="max-w-[420px] truncate border-b border-r border-border px-3 py-1 align-top whitespace-nowrap"
                      :title="cell"
                    >
                      {{ cell }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p v-if="currentSheet?.truncated" class="mt-2 text-xs text-muted-foreground">
              内容较多，只显示前 {{ MAX_ROWS }} 行、{{ MAX_COLUMNS }} 列。下载原文件可以看全。
            </p>
          </div>

          <!-- 纯文本 -->
          <pre v-else class="font-sans text-[13px] leading-[1.6] break-words whitespace-pre-wrap p-4 text-foreground">{{ textContent }}</pre>
        </div>

        <!-- 加载中 -->
        <div v-if="status === 'loading'" class="flex h-full flex-col items-center justify-center gap-3 p-8 text-center" role="status">
          <LoaderCircle :size="24" :stroke-width="1.75" class="animate-spin text-primary" aria-hidden="true" />
          <p class="text-sm text-muted-foreground">正在读取「{{ fileName || heading }}」，文件较大时需要等一会儿…</p>
        </div>

        <!-- 失败：说清楚原因和下一步 -->
        <div v-else-if="status === 'error'" class="flex h-full flex-col items-center justify-center gap-3 p-8 text-center" role="alert">
          <div class="flex size-10 items-center justify-center rounded-lg bg-grade-high-bg text-grade-high">
            <FileWarning :size="24" :stroke-width="1.75" aria-hidden="true" />
          </div>
          <p class="text-base font-semibold text-foreground">{{ failure?.title }}</p>
          <p class="max-w-[460px] text-sm leading-[1.6] text-muted-foreground">{{ failure?.hint }}</p>
          <div class="flex flex-wrap items-center justify-center gap-2">
            <Button v-if="kind !== 'unsupported'" variant="outline" size="sm" @click="load()">
              <RefreshCw :size="16" :stroke-width="1.75" />
              重试
            </Button>
            <Button v-if="fileUrl" size="sm" as-child>
              <a :href="fileUrl" download>
                <Download :size="16" :stroke-width="1.75" />
                下载原文件
              </a>
            </Button>
          </div>
        </div>
      </div>
    </DialogContent>
  </Dialog>
</template>

<style>
/* docx-preview 自带灰底与大阴影，这里换成项目里的卡片风格；定位到的段落用主色浅底标出 */
.docx-host .docx-wrapper {
  background: transparent;
  padding: 0;
}

.docx-host .docx-wrapper > section.docx {
  border: 1px solid var(--border);
  box-shadow: var(--shadow-card);
  margin-bottom: 16px;
}

.docx-host .docx-hit {
  background: var(--primary-soft);
  outline: 1px solid var(--primary);
  outline-offset: 2px;
}
</style>
