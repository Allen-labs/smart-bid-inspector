/**
 * 在线阅读器只挂一个。
 *
 * 阅读器的状态（components/viewer/useDocumentViewer）是全站共用的一份，页面里挂几个 <DocumentViewer>
 * 就会同时弹出几个一样的窗口。材料页签、招标要求清单页签、向导都要“查看原文”，所以由这里登记：
 * 谁先挂载谁负责渲染弹层，后挂载的只登记不渲染；先挂载的走了，剩下里最早的那个接手。
 *
 * host 必须是响应式的。登记发生在 onMounted（首帧渲染之后），如果 host 是普通变量，
 * isHost 这个 computed 在首帧求值时读到 null 就会一直缓存 false，登记也不会让它重算，
 * 结果是所有宿主都不渲染——表现就是“点查看原文没有任何反应”。
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

const consumers: symbol[] = []
const host = ref<symbol | null>(null)

export function useViewerHost() {
  const id = Symbol('viewer-host')
  const isHost = computed(() => host.value === id)

  onMounted(() => {
    consumers.push(id)
    host.value ??= id
  })

  onBeforeUnmount(() => {
    const index = consumers.indexOf(id)
    if (index >= 0) consumers.splice(index, 1)
    if (host.value === id) host.value = consumers[0] ?? null
  })

  return { isHost }
}
