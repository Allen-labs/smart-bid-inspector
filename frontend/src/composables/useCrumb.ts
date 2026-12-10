/**
 * 顶栏面包屑的中间一层。
 *
 * 顶栏只说“你在哪”：上一级（路由 meta.parent）、当前页；标题与说明由页面自己的页头承载。
 * 像项目工作区这种“项目 / 某某项目 / 分析”有三层的地方，页面用 setCrumb 把中间一层放进来；
 * 路由一切换就清空，下一页不从上一页继承。
 */
import { shallowRef } from 'vue'

export interface Crumb {
  label: string
  to?: string
}

const extra = shallowRef<Crumb | null>(null)

/** 页面离开时清掉，避免带着上一个项目的名字进下一个页面 */
export function resetCrumb() {
  extra.value = null
}

export function useCrumb() {
  return { extra, setCrumb: (crumb: Crumb | null) => (extra.value = crumb) }
}
