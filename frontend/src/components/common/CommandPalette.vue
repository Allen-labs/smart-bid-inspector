<script setup lang="ts">
/**
 * 命令面板：Ctrl+K / 顶栏搜索打开。搜项目与投标人，回车进项目；
 * 再带几个快捷动作。键盘上下选择、回车打开、Esc 关闭。
 */
import { useQuery } from '@tanstack/vue-query'
import { Bot, FolderKanban, Plus, Radar, Search, SlidersHorizontal, UserRound } from '@lucide/vue'
import { computed, nextTick, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { useProjects } from '@/composables/useData'
import { analysisSource } from '@/lib/data'

const open = ref(false)
const keyword = ref('')
const active = ref(0)
const input = ref<HTMLInputElement | null>(null)
const router = useRouter()

/* 项目与投标人：项目来自总览的项目列表；投标人按项目从材料里带出来。
   面板挂在每一页上，只在打开时才去取，否则打开任意一页都会先跑一遍项目列表。 */
const { data: projectsData } = useProjects(open)

const biddersQuery = useQuery({
  queryKey: ['palette', 'bidders'],
  queryFn: async () => {
    const projects = projectsData.value ?? []
    const entries = await Promise.all(
      projects.map(async (project) => {
        try {
          const board = await analysisSource.getMaterials(project.id)
          return board.bidders.map((bidder) => ({ projectId: project.id, projectName: project.name, name: bidder.name }))
        } catch {
          return []
        }
      }),
    )
    return entries.flat()
  },
  enabled: open,
  staleTime: 5 * 60 * 1000,
})

interface Item {
  id: string
  group: '项目' | '投标人' | '动作'
  label: string
  hint: string
  icon: typeof FolderKanban
  run: () => void
}

const ACTIONS: Array<{ id: string; label: string; hint: string; icon: typeof FolderKanban; to: string }> = [
  { id: 'act-new', label: '新建项目', hint: '填项目信息，上传材料', icon: Plus, to: '/projects/new' },
  { id: 'nav-overview', label: '去总览', hint: '风险的全貌与进行中的分析', icon: Radar, to: '/' },
  { id: 'nav-rules', label: '去规则库', hint: '系统按什么规则找线索', icon: SlidersHorizontal, to: '/rules' },
  { id: 'nav-retrieval', label: '去检索平台', hint: '接入检索源来补证', icon: Search, to: '/retrieval' },
  { id: 'nav-agent', label: '去智能体', hint: '模型与规则怎么配合', icon: Bot, to: '/agent' },
]

const items = computed<Item[]>(() => {
  const q = keyword.value.trim().toLowerCase()
  const list: Item[] = []

  const projects = projectsData.value ?? []
  const matchedProjects = projects.filter((project) => !q || project.name.toLowerCase().includes(q))
  for (const project of matchedProjects.slice(0, q ? 8 : 5)) {
    list.push({
      id: `project-${project.id}`,
      group: '项目',
      label: project.name,
      hint: `${project.bidder_count} 家投标人 · ${project.document_count} 份材料`,
      icon: FolderKanban,
      run: () => void router.push(`/projects/${project.id}`),
    })
  }

  if (q) {
    for (const bidder of (biddersQuery.data.value ?? []).filter((bidder) => bidder.name.toLowerCase().includes(q)).slice(0, 8)) {
      list.push({
        id: `bidder-${bidder.projectId}-${bidder.name}`,
        group: '投标人',
        label: bidder.name,
        hint: bidder.projectName,
        icon: UserRound,
        run: () => void router.push(`/projects/${bidder.projectId}`),
      })
    }
  }

  for (const action of ACTIONS) {
    if (q && !action.label.toLowerCase().includes(q)) continue
    list.push({ id: action.id, group: '动作', label: action.label, hint: action.hint, icon: action.icon, run: () => void router.push(action.to) })
  }

  return list
})

/* 供模板渲染的分组：相邻同名组只显示一次组名 */
const GROUP_LABEL: Record<Item['group'], string> = { 项目: '项目', 投标人: '投标人', 动作: '动作' }

watch(items, () => {
  active.value = 0
})
watch(open, async (value) => {
  keyword.value = ''
  active.value = 0
  if (value) {
    await nextTick()
    input.value?.focus()
  }
})

function choose(item: Item) {
  open.value = false
  item.run()
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'ArrowDown') {
    event.preventDefault()
    active.value = (active.value + 1) % Math.max(1, items.value.length)
  } else if (event.key === 'ArrowUp') {
    event.preventDefault()
    active.value = (active.value - 1 + items.value.length) % Math.max(1, items.value.length)
  } else if (event.key === 'Enter') {
    event.preventDefault()
    const item = items.value[active.value]
    if (item) choose(item)
  }
}

defineExpose({
  open,
  show: () => {
    open.value = true
  },
})
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="gap-0 p-0 sm:max-w-[600px]" @keydown="onKeydown">
      <DialogHeader class="sr-only">
        <DialogTitle>搜索</DialogTitle>
        <DialogDescription>搜项目、搜投标人，或直接去某个页面</DialogDescription>
      </DialogHeader>
      <div class="flex items-center gap-2 border-b border-border px-3">
        <Search :size="16" :stroke-width="1.5" class="shrink-0 text-muted-foreground" aria-hidden="true" />
        <input
          ref="input"
          v-model="keyword"
          class="h-11 w-full bg-transparent text-sm outline-none placeholder:text-muted-foreground"
          placeholder="搜项目名或投标人名，如“照明”“昶垣”…"
          aria-label="搜项目或投标人"
        />
      </div>
      <ul class="max-h-[360px] overflow-y-auto p-1.5" role="listbox" aria-label="可选项">
        <template v-for="(item, index) in items" :key="item.id">
          <li
            v-if="index === 0 || items[index - 1]?.group !== item.group"
            class="px-2 pt-2 pb-1 text-[11px] font-medium tracking-[0.06em] text-foreground-3"
          >
            {{ GROUP_LABEL[item.group] }}
          </li>
          <li role="option" :aria-selected="index === active">
            <button
              class="flex w-full items-center gap-2 rounded-md px-2 py-2 text-left text-sm transition-colors"
              :class="index === active ? 'bg-primary-soft text-foreground' : 'text-foreground hover:bg-secondary'"
              @mouseenter="active = index"
              @click="choose(item)"
            >
              <component :is="item.icon" :size="16" :stroke-width="1.75" class="shrink-0" :class="index === active ? 'text-primary' : 'text-muted-foreground'" aria-hidden="true" />
              <span class="min-w-0 flex-1 truncate">{{ item.label }}</span>
              <span class="shrink-0 text-xs text-muted-foreground">{{ item.hint }}</span>
            </button>
          </li>
        </template>

        <li v-if="keyword && biddersQuery.isFetching.value" class="px-3 py-2 text-center text-xs text-muted-foreground">
          正在找投标人…
        </li>
        <li v-if="!items.length" class="px-3 py-8 text-center">
          <p class="text-sm text-foreground">没有匹配的项目、投标人或动作</p>
          <p class="mt-1 text-xs text-muted-foreground">换个关键词再试；清空输入框可以看到全部快捷动作。</p>
        </li>
      </ul>
      <p class="flex gap-4 border-t border-border px-3 py-2 text-xs text-muted-foreground">
        <span>↑↓ 选择</span><span>回车打开</span><span>Esc 关闭</span>
      </p>
    </DialogContent>
  </Dialog>
</template>
