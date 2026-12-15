<script setup lang="ts">
/**
 * 总览：打开系统第一眼看清全局——多少项目、风险怎么分布、标前与标中哪几项特征命中最多、
 * 哪些项目需要优先处理、正在分析什么、还有什么待办。
 * 所有数字与状态来自 GET /api/overview（按当前用户的数据范围过滤）；
 * 有分析在跑时每两秒刷新，空闲时三十秒刷新一次。
 */
import { FolderKanban, Info, TriangleAlert } from '@lucide/vue'
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { toast } from 'vue-sonner'

import EmptyState from '@/components/common/EmptyState.vue'
import ErrorNotice from '@/components/common/ErrorNotice.vue'
import GradePill from '@/components/common/GradePill.vue'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { useOverviewData } from '@/composables/useOverviewData'
import AppShell from '@/layouts/AppShell.vue'
import type { OverviewProjectRow } from '@/lib/types/overview'

const { data, isPending, error, refetch } = useOverviewData()

const snapshot = computed(() => data.value ?? null)
const projects = computed(() => snapshot.value?.projects ?? [])
/** 一个项目都没有：给体面的空态，不摆一排 0 */
const isEmpty = computed(() => !isPending.value && !error.value && projects.value.length === 0)

/* ---------------------------------- 排序与筛选 ---------------------------------- */

const GRADE_RANK: Record<string, number> = {
  重点核查: 0,
  重点关注: 0,
  疑似异常: 1,
  疑似风险: 1,
  一般关注: 2,
  暂无法评级: 3,
  未发现异常: 4,
}
const rankOf = (grade: string | null | undefined) => (grade && grade in GRADE_RANK ? GRADE_RANK[grade]! : 9)
const runningIds = computed(() => new Set((snapshot.value?.running ?? []).map((item) => item.project_id)))

const sortedProjects = computed(() =>
  [...projects.value].sort(
    (a, b) =>
      Number(runningIds.value.has(b.id)) - Number(runningIds.value.has(a.id)) ||
      rankOf(a.grade) - rankOf(b.grade) ||
      rankOf(a.pre_grade) - rankOf(b.pre_grade) ||
      b.pending_count - a.pending_count ||
      b.clue_count - a.clue_count ||
      (b.pre_finding_count ?? 0) - (a.pre_finding_count ?? 0),
  ),
)
const pendingProjects = computed(() => sortedProjects.value.filter((item) => item.pending_count > 0))
const highProjects = computed(() => sortedProjects.value.filter((item) => ['重点核查', '重点关注'].includes(item.grade ?? '')))

type FilterKey = 'all' | 'pending' | 'high'
const filter = ref<FilterKey>('all')
const filterCounts = computed(() => ({
  all: sortedProjects.value.length,
  pending: pendingProjects.value.length,
  high: highProjects.value.length,
}))
const visibleProjects = computed(() =>
  filter.value === 'pending' ? pendingProjects.value : filter.value === 'high' ? highProjects.value : sortedProjects.value,
)
const filterTabs: Array<{ key: FilterKey; label: string }> = [
  { key: 'all', label: '全部' },
  { key: 'pending', label: '待复核' },
  { key: 'high', label: '重点项目' },
]

/** 进入当前项目：挑最要紧的一个（排序后的第一个），没有就不显示入口 */
const currentProject = computed(() => sortedProjects.value[0] ?? null)

/* ---------------------------------- 顶部指标带 ---------------------------------- */

const metrics = computed(() => new Map((snapshot.value?.metrics ?? []).map((item) => [item.key, item])))
const statMetrics = computed(() =>
  (['projects', 'analysed', 'clues', 'pending'] as const).map((key) => metrics.value.get(key)).filter(Boolean),
)

/* ---------------------------------- 风险分布 ---------------------------------- */

const TONE_OF: Record<string, string> = {
  重点核查: 'high',
  重点关注: 'high',
  疑似异常: 'suspect',
  疑似风险: 'suspect',
  一般关注: 'watch',
  暂无法评级: 'none',
  未发现异常: 'ok',
  未发现异常线索: 'ok',
}
const midGrades = computed(() => snapshot.value?.grades ?? [])
const gradeTotal = computed(() => midGrades.value.reduce((sum, row) => sum + row.count, 0))
const GRADE_FAMILY = [
  ['重点', 'high'],
  ['疑似', 'suspect'],
  ['一般关注', 'watch'],
  ['未发现异常', 'ok'],
  ['暂无法评级', 'none'],
] as const
const preFamilies = computed(() => {
  const by = new Map<string, number>()
  for (const project of projects.value) {
    if (!project.pre_grade) continue
    const tone = TONE_OF[project.pre_grade] ?? 'none'
    by.set(tone, (by.get(tone) ?? 0) + 1)
  }
  return GRADE_FAMILY.map(([label, tone]) => ({ label, tone, n: by.get(tone) ?? 0 }))
})
const preWithGrade = computed(() => projects.value.filter((item) => item.pre_grade).length)
const preClueTotal = computed(() => projects.value.reduce((sum, item) => sum + (item.pre_finding_count ?? 0), 0))

/* ---------------------------------- 智能体近况 ---------------------------------- */

const agent = computed(() => snapshot.value?.agent ?? null)
const agentFacts = computed(() => {
  const a = agent.value
  if (!a) return []
  return [
    { label: '分析运行', value: a.runs },
    { label: '含模型意见', value: a.runs_with_model },
    { label: '完成项目归纳', value: a.synthesised },
    { label: '知识检索', value: a.retrievals },
  ]
})

/* ---------------------------------- 特征命中 ---------------------------------- */

const preTraitRows = computed(() => {
  const rows = snapshot.value?.pre_categories ?? []
  const max = Math.max(1, ...rows.map((row) => row.hits))
  return rows.map((row) => ({ key: row.key, name: row.name, hits: row.hits, width: Math.round((row.hits / max) * 100) }))
})
const preHitTotal = computed(() => (snapshot.value?.pre_categories ?? []).reduce((sum, row) => sum + row.hits, 0))
const MID_TRAIT_ROWS = [
  { key: 'B1', name: '同人编制' },
  { key: 'B2', name: '联系人一致' },
  { key: 'B3', name: '文件异常一致' },
  { key: 'B4', name: '文件相互混装' },
  { key: 'B5', name: '评标打分异常' },
  { key: 'B6+B10', name: '投标人关联关系' },
  { key: 'B7', name: '约定特定中标' },
  { key: 'B8', name: '陪标' },
]
const midTraitRows = computed(() => {
  const by = new Map((snapshot.value?.categories ?? []).map((row) => [row.key, row.hits]))
  const rows = MID_TRAIT_ROWS.map((row) => ({
    key: row.key,
    name: row.name,
    hits: row.key === 'B6+B10' ? (by.get('B6') ?? 0) + (by.get('B10') ?? 0) : (by.get(row.key) ?? 0),
  }))
  const max = Math.max(1, ...rows.map((row) => row.hits))
  return rows.map((row) => ({ ...row, width: Math.round((row.hits / max) * 100) }))
})

/* ---------------------------------- 项目与特征矩阵 ---------------------------------- */

const MATRIX_COLUMNS = [
  { key: 'B1', label: '同人编制', name: '同人编制' },
  { key: 'B2', label: '联系人一致', name: '联系人一致' },
  { key: 'B3', label: '文件异常', name: '文件异常一致' },
  { key: 'B4', label: '相互混装', name: '文件相互混装' },
  { key: 'B5', label: '打分异常', name: '评标打分异常' },
  { key: 'B6', label: '股东关联', name: '股东关联' },
  { key: 'B7', label: '约定中标', name: '约定特定中标' },
  { key: 'B8', label: '陪标', name: '陪标' },
  { key: 'B10', label: '保证金同源', name: '保证金同源' },
]
const shadeOf = (n: number) => (n >= 7 ? 'c4' : n >= 4 ? 'c3' : n >= 2 ? 'c2' : 'c1')
const matrixRows = computed(() =>
  [...projects.value]
    .sort((a, b) => b.clue_count - a.clue_count)
    .map((project) => {
      const counts = project.trait_counts ?? {}
      const gaps = new Set(project.gaps ?? [])
      const cells = MATRIX_COLUMNS.map((column) => {
        const n = counts[column.name] ?? 0
        return { key: column.key, n, na: !n && gaps.has(column.name), shade: n ? shadeOf(n) : '' }
      })
      return { project, cells }
    }),
)
const naCells = computed(() => matrixRows.value.reduce((sum, row) => sum + row.cells.filter((cell) => cell.na).length, 0))
const gapProjects = computed(() => projects.value.filter((item) => (item.gaps ?? []).length > 0))
const gapNames = computed(() => [...new Set(projects.value.flatMap((item) => item.gaps ?? []))])

/* ---------------------------------- 最近完成 ---------------------------------- */

const STAGE_LABEL: Record<string, string> = { pre: '招标文件分析', mid: '投标文件分析' }
const MODE_LABEL: Record<string, string> = { 'rule+model': '规则加智能体意见', rule: '仅规则' }
const recentRows = computed(() => {
  const seen = new Set<string>()
  return [...(snapshot.value?.recent ?? [])]
    .sort((a, b) => new Date(b.finished_at).getTime() - new Date(a.finished_at).getTime())
    .filter((row) => {
      const key = `${row.project_id}:${row.stage}`
      if (seen.has(key)) return false
      seen.add(key)
      return true
    })
    .slice(0, 5)
})

function shortTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '—'
  const pad = (value: number) => String(value).padStart(2, '0')
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}
function analysisPath(project: Pick<OverviewProjectRow, 'id'>): string {
  return `/projects/${project.id}/analysis`
}
function scrollToRecent(): void {
  document.querySelector('#recent')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}
function pendingAction(): void {
  toast.info('待办处理入口在项目列表与分析页', { description: '正在打开项目列表' })
}
</script>

<template>
  <AppShell>
    <div class="ov-page">
      <header class="ov-head">
        <div>
          <h1 class="ov-h1">总览</h1>
          <p class="ov-lead">各项目最近一次分析的风险分布、标前与标中的特征命中，以及需要优先处理的项目。</p>
        </div>
        <div class="ov-actions">
          <Button variant="outline" size="sm" @click="scrollToRecent">运行近况</Button>
          <Button v-if="currentProject" size="sm" as-child>
            <RouterLink :to="analysisPath(currentProject)">进入项目</RouterLink>
          </Button>
          <Button v-else size="sm" as-child>
            <RouterLink to="/projects/new">新建项目</RouterLink>
          </Button>
        </div>
      </header>

      <ErrorNotice v-if="error" :error="error" @retry="refetch()" />

      <!-- 加载：按版式给骨架 -->
      <div v-else-if="isPending" class="flex flex-col gap-5" aria-hidden="true">
        <div class="flex gap-8">
          <div v-for="index in 4" :key="index" class="flex flex-col gap-2.5">
            <Skeleton class="h-3 w-14" />
            <Skeleton class="h-7 w-16" />
          </div>
        </div>
        <section class="panel p-5"><Skeleton class="h-72 w-full" /></section>
        <section class="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <div class="panel p-5"><Skeleton class="h-48 w-full" /></div>
          <div class="panel p-5"><Skeleton class="h-48 w-full" /></div>
        </section>
        <section class="panel p-5"><Skeleton class="h-64 w-full" /></section>
        <section class="panel p-5"><Skeleton class="h-52 w-full" /></section>
      </div>

      <!-- 空：一个项目都没有 -->
      <EmptyState
        v-else-if="isEmpty"
        :icon="FolderKanban"
        title="还没有项目"
        description="新建项目、上传招标与投标文件并开始分析后，这里会给出风险分布与标前、标中的特征命中。"
      >
        <Button size="lg" as-child>
          <RouterLink to="/projects/new">新建项目</RouterLink>
        </Button>
      </EmptyState>

      <template v-else-if="snapshot">
        <!-- 一、指标带 -->
        <section class="ov-stats" aria-label="项目统计">
          <div v-for="metric in statMetrics" :key="metric!.key" :title="metric!.how">
            <span>{{ metric!.label }}</span>
            <b class="num">{{ metric!.value }}</b>
          </div>
          <p>
            待复核项目 <b class="num">{{ pendingProjects.length }}</b> 个
            <span>数据截至 {{ shortTime(snapshot.generated_at) }}</span>
          </p>
        </section>

        <!-- 二、风险分布 + 智能体近况 -->
        <section class="ov-ops">
          <section class="panel">
            <header class="ov-panel-h">
              <h2>风险分布</h2>
              <span>各项目最近一次分析，无结果不计入五档分布</span>
            </header>
            <div class="ov-risk-dist">
              <div>
                <h3>标中 · 投标文件围标串标</h3>
                <ul>
                  <li v-for="row in midGrades" :key="row.grade">
                    <GradePill :grade="row.grade" />
                    <span class="ov-track">
                      <i :class="TONE_OF[row.grade] ?? 'none'" :style="{ width: `${Math.round((row.count / Math.max(1, gradeTotal)) * 100)}%` }" />
                    </span>
                    <b class="num">{{ row.count }}</b>
                  </li>
                </ul>
              </div>
              <div>
                <h3>标前 · 采购文件排他性</h3>
                <div class="ov-risk-line">
                  <span>项目结论</span>
                  <div class="ov-stackbar">
                    <i
                      v-for="part in preFamilies.filter((item) => item.n > 0)"
                      :key="part.tone"
                      :class="part.tone"
                      :style="{ width: `${(part.n / Math.max(1, preWithGrade)) * 100}%` }"
                    />
                  </div>
                  <div class="ov-risk-vals">
                    <span v-for="part in preFamilies.filter((item) => item.n > 0)" :key="part.tone">
                      <i class="ov-dot" :class="part.tone" />{{ part.label }} <b class="num">{{ part.n }}</b>
                    </span>
                  </div>
                </div>
                <span class="ov-dist-detail">{{ preWithGrade }} 个项目有标前结论，共 {{ preClueTotal }} 条标前线索。</span>
              </div>
            </div>
          </section>

          <section class="panel">
            <header class="ov-panel-h">
              <h2>智能体近况</h2>
              <span>近 {{ agent?.period_days ?? 7 }} 天 · {{ agent?.model_label ?? '默认配置' }}</span>
            </header>
            <dl class="ov-agent-facts">
              <div v-for="fact in agentFacts" :key="fact.label">
                <dt>{{ fact.label }}</dt>
                <dd class="num">{{ fact.value }}<small>次</small></dd>
              </div>
            </dl>
            <div class="ov-agent-status">
              <span>{{ agent?.model_configured ? '模型服务已配置' : '模型服务未配置' }}</span>
              <span>出网检索{{ agent?.web_search_available ? '可用' : '当前不可用' }}</span>
            </div>
            <p class="ov-agent-boundary">以上为实际运行记录，不是各项目能力开关。没有检索结果与检索服务不可用是两件事。</p>
          </section>
        </section>

        <!-- 三、项目工作清单 + 复核队列 -->
        <section class="ov-workbench">
          <div class="ov-wb-main">
            <header class="ov-wb-title">
              <div>
                <h2>项目工作清单</h2>
                <p>分析中优先，标中与标前等级、待复核数量辅助排序</p>
              </div>
              <RouterLink v-if="currentProject" :to="analysisPath(currentProject)">进入当前项目 →</RouterLink>
            </header>
            <div class="ov-filters" role="tablist" aria-label="项目筛选">
              <button
                v-for="tab in filterTabs"
                :key="tab.key"
                type="button"
                role="tab"
                :aria-pressed="filter === tab.key"
                @click="filter = tab.key"
              >
                {{ tab.label }} {{ filterCounts[tab.key] }}
              </button>
              <span>{{ visibleProjects.length }} 个项目</span>
            </div>
            <div class="ov-table-wrap">
              <table class="ov-projects">
                <thead>
                  <tr>
                    <th>项目名称</th>
                    <th>当前结论</th>
                    <th class="r">线索</th>
                    <th class="r">待复核</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="project in visibleProjects" :key="project.id" data-project-row>
                    <td>
                      <RouterLink class="ov-project-name" :to="analysisPath(project)">{{ project.name }}</RouterLink>
                      <span class="ov-project-context">
                        {{ project.industry_name ?? '—' }} · 招标文件 {{ project.pre_finding_count ?? 0 }} 条{{
                          runningIds.has(project.id) ? ' · 分析中' : ''
                        }}
                      </span>
                    </td>
                    <td><GradePill :grade="project.grade" /></td>
                    <td class="r num">{{ project.clue_count }}</td>
                    <td class="r num">{{ project.pending_count }}</td>
                    <td class="ov-project-go">
                      <RouterLink v-if="project.pending_count" :to="analysisPath(project)">复核 ›</RouterLink>
                      <span v-else>—</span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <footer class="ov-wb-foot">
              <span><Info :size="14" :stroke-width="1.75" aria-hidden="true" />线索不是认定结论，逐项复核后再形成正式意见</span>
              <a href="#recent" @click.prevent="scrollToRecent">查看最近完成</a>
            </footer>
          </div>

          <aside class="ov-wb-side">
            <header class="ov-queue-heading">
              <h2>复核队列</h2>
              <p><b class="num">{{ metrics.get('pending')?.value ?? 0 }}</b> 条线索待复核</p>
            </header>
            <ol class="ov-queue">
              <li v-for="project in pendingProjects" :key="project.id">
                <RouterLink :to="analysisPath(project)">
                  <span class="ov-queue-count num">{{ project.pending_count }}</span>
                  <span class="ov-queue-label">条待复核</span>
                  <strong>{{ project.name }}</strong>
                  <span class="ov-queue-grade">{{ project.grade ?? '待分析' }} ›</span>
                </RouterLink>
              </li>
            </ol>
            <div class="ov-gap-section">
              <h3><TriangleAlert :size="15" :stroke-width="1.75" aria-hidden="true" />运行与待办</h3>
              <dl class="ov-tasks">
                <div v-for="item in snapshot.todo" :key="item.key">
                  <dt>{{ item.label }}</dt>
                  <dd class="num">{{ item.value }}</dd>
                </div>
                <div>
                  <dt>分析中项目</dt>
                  <dd class="num">{{ snapshot.running.length }}</dd>
                </div>
              </dl>
              <p class="ov-running">
                {{ snapshot.running.length ? `${snapshot.running.map((item) => item.project_name).join('、')}正在分析。` : '当前没有正在进行的分析。' }}
              </p>
            </div>
            <div class="ov-gap-section">
              <h3>
                <TriangleAlert :size="15" :stroke-width="1.75" aria-hidden="true" />资料待补充
                <span>{{ gapProjects.length }} 个项目</span>
              </h3>
              <ul v-if="gapNames.length">
                <li v-for="name in gapNames" :key="name">{{ name }}</li>
              </ul>
              <p v-else class="ov-running">资料齐全，没有待补充项。</p>
              <button type="button" class="ov-gap-link" @click="pendingAction">查看缺失资料 ›</button>
            </div>
          </aside>
        </section>

        <!-- 四、标前 / 标中特征命中 -->
        <section class="ov-evidence">
          <section class="panel">
            <header class="ov-panel-h">
              <h2>标前特征命中</h2>
              <span>采购文件排他性 · {{ preHitTotal }} 条线索</span>
            </header>
            <ol class="ov-traits">
              <li v-for="row in preTraitRows" :key="row.key">
                <span class="ov-trait-name">{{ row.name }}</span>
                <span class="ov-trait-track"><i :style="{ width: `${row.width}%` }" /></span>
                <b class="num">{{ row.hits }}</b>
              </li>
            </ol>
          </section>
          <section class="panel">
            <header class="ov-panel-h">
              <h2>标中特征命中</h2>
              <span>股东关联与保证金同源合并展示</span>
            </header>
            <ol class="ov-traits">
              <li v-for="row in midTraitRows" :key="row.key">
                <span class="ov-trait-name">{{ row.name }}</span>
                <span class="ov-trait-track"><i :style="{ width: `${row.width}%` }" /></span>
                <b class="num">{{ row.hits }}</b>
              </li>
            </ol>
          </section>
        </section>

        <!-- 五、项目与特征矩阵 -->
        <section class="panel ov-matrix-panel">
          <header class="ov-panel-h">
            <h2>项目与特征矩阵</h2>
            <span>标中投标文件分析 · 数字表示命中的线索数</span>
            <span class="ov-mx-legend">颜色越深表示命中线索越多 · 斜纹表示缺资料</span>
          </header>
          <div class="ov-mx-wrap">
            <table class="ov-mx">
              <colgroup>
                <col style="width: 280px" />
                <col v-for="column in MATRIX_COLUMNS" :key="column.key" />
              </colgroup>
              <thead>
                <tr>
                  <th class="p">项目</th>
                  <th v-for="column in MATRIX_COLUMNS" :key="column.key">{{ column.label }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in matrixRows" :key="row.project.id">
                  <th class="p"><span :title="row.project.name">{{ row.project.name }}</span></th>
                  <td
                    v-for="cell in row.cells"
                    :key="cell.key"
                    :class="cell.n ? cell.shade : cell.na ? 'na' : ''"
                    :title="cell.n ? `${MATRIX_COLUMNS.find((c) => c.key === cell.key)?.label}：命中 ${cell.n} 条线索` : cell.na ? '缺资料，未分析' : ''"
                  >
                    {{ cell.n || '' }}
                  </td>
                </tr>
              </tbody>
            </table>
            <p class="ov-mx-note">
              共 {{ naCells }} 项因资料不足没有分析。<a href="#recent" @click.prevent="pendingAction">查看缺失资料</a>
            </p>
          </div>
        </section>

        <!-- 六、最近完成 -->
        <section id="recent" class="panel">
          <header class="ov-panel-h">
            <h2>最近完成</h2>
            <span>同一项目同一阶段只列最近一次</span>
            <span class="ov-mx-legend">按完成时间倒序，展示最近五次</span>
          </header>
          <div class="ov-recent-wrap">
            <table class="ov-recent">
              <thead>
                <tr>
                  <th>项目</th>
                  <th>阶段</th>
                  <th>结论</th>
                  <th class="r">线索</th>
                  <th>分析方法</th>
                  <th>完成时间</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in recentRows" :key="row.run_id">
                  <td class="strong">{{ row.project_name }}</td>
                  <td class="mut">{{ STAGE_LABEL[row.stage] ?? row.stage_name }}</td>
                  <td><GradePill :grade="row.grade" /></td>
                  <td class="r num strong">{{ row.clue_count }}</td>
                  <td>{{ MODE_LABEL[row.mode] ?? row.mode }}</td>
                  <td class="mut num">{{ shortTime(row.finished_at) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </template>
    </div>
  </AppShell>
</template>

<style scoped>
.ov-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.ov-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  min-height: 62px;
}
.ov-h1 {
  color: #172035;
  font-size: 26px;
  line-height: 1.3;
  font-weight: 600;
}
.ov-lead {
  margin-top: 5px;
  color: #667387;
  font-size: 13px;
}
.ov-actions {
  display: flex;
  flex: none;
  align-items: center;
  gap: 8px;
}

/* 指标带 */
.ov-stats {
  display: flex;
  align-items: center;
  padding-bottom: 14px;
  border-bottom: 1px solid #dce1e8;
}
.ov-stats > div {
  width: 136px;
  padding-left: 28px;
  border-left: 1px solid #dfe4eb;
}
.ov-stats > div:first-child {
  padding-left: 0;
  border-left: 0;
}
.ov-stats > div > span {
  display: block;
  color: #637086;
  font-size: 13px;
}
.ov-stats > div > b {
  display: block;
  margin-top: 4px;
  color: #202c42;
  font-size: 27px;
  line-height: 1.2;
  font-weight: 600;
}
.ov-stats > p {
  margin-left: auto;
  padding-left: 28px;
  border-left: 1px solid #dfe4eb;
  color: #24334d;
  font-size: 14px;
}
.ov-stats > p > b {
  margin-right: 8px;
  font-size: 19px;
}
.ov-stats > p > span {
  display: block;
  margin-top: 3px;
  color: #667489;
  font-size: 12px;
}

/* 工作台 */
.ov-workbench {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 324px;
  overflow: hidden;
  background: #fff;
  border: 1px solid #d7dee8;
  border-radius: 10px;
  box-shadow: var(--shadow-card);
}
.ov-wb-main {
  display: flex;
  min-width: 0;
  flex-direction: column;
}
.ov-wb-title,
.ov-queue-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 62px;
  padding: 12px 20px;
}
.ov-wb-title h2,
.ov-queue-heading h2 {
  color: #172035;
  font-size: 17px;
  font-weight: 600;
}
.ov-wb-title p,
.ov-queue-heading p {
  margin-top: 3px;
  color: #69768b;
  font-size: 12px;
}
.ov-wb-title > a {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--primary);
  font-size: 13px;
  white-space: nowrap;
}
.ov-filters {
  display: flex;
  align-items: center;
  gap: 20px;
  min-height: 43px;
  margin: 0 20px;
  border-bottom: 1px solid #e3e7ed;
}
.ov-filters button {
  position: relative;
  height: 43px;
  padding: 0;
  border: 0;
  background: transparent;
  color: #5f6d83;
  font-size: 13px;
  cursor: pointer;
}
.ov-filters button[aria-pressed='true'] {
  color: var(--primary);
  font-weight: 600;
}
.ov-filters button[aria-pressed='true']::after {
  content: '';
  position: absolute;
  right: 0;
  bottom: -1px;
  left: 0;
  height: 2px;
  background: var(--primary);
}
.ov-filters > span {
  margin-left: auto;
  color: #748198;
  font-size: 12px;
}
.ov-table-wrap {
  flex: 1;
}
.ov-projects {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
}
.ov-projects th {
  height: 40px;
  padding: 0 9px;
  background: #f8f9fb;
  color: #647187;
  font-size: 12px;
  font-weight: 500;
  text-align: left;
}
.ov-projects th:first-child,
.ov-projects td:first-child {
  width: auto;
  padding-left: 20px;
}
.ov-projects th:nth-child(2) {
  width: 140px;
}
.ov-projects th:nth-child(3),
.ov-projects th:nth-child(4) {
  width: 60px;
}
.ov-projects th:last-child {
  width: 64px;
  padding-right: 20px;
}
.ov-projects td {
  padding: 13px 9px 14px;
  border-top: 1px solid #e9ecf1;
  vertical-align: middle;
}
.ov-projects td.r {
  padding-left: 0;
  text-align: right;
  font-weight: 600;
}
.ov-projects tbody tr:hover {
  background: #fafbfd;
}
.ov-project-name {
  display: block;
  color: #21385f;
  font-size: 14px;
  font-weight: 500;
  line-height: 1.6;
}
.ov-project-name:hover {
  color: var(--primary);
  text-decoration: underline;
  text-underline-offset: 3px;
}
.ov-project-context {
  display: block;
  margin-top: 4px;
  color: #738096;
  font-size: 12px;
}
.ov-project-go {
  padding-right: 20px;
  text-align: right;
}
.ov-project-go a {
  color: var(--primary);
  font-size: 13px;
  white-space: nowrap;
}
.ov-project-go span {
  color: #7b889c;
}
.ov-wb-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: auto;
  padding: 16px 20px;
  border-top: 1px solid #e4e8ef;
  color: #768298;
  font-size: 12px;
}
.ov-wb-foot > span {
  display: flex;
  align-items: center;
  gap: 6px;
}
.ov-wb-foot > a {
  color: var(--primary);
  white-space: nowrap;
}
.ov-wb-side {
  min-width: 0;
  border-left: 1px solid #dfe4ec;
  background: #fbfcfd;
}
.ov-queue-heading {
  border-bottom: 1px solid #e4e8ef;
}
.ov-queue-heading h2 {
  font-size: 15px;
}
.ov-queue-heading p {
  margin: 0;
}
.ov-queue-heading p b {
  margin-right: 4px;
  color: #25334b;
  font-size: 22px;
}
.ov-queue > li {
  border-bottom: 1px solid #e7ebf0;
}
.ov-queue a {
  display: grid;
  grid-template-columns: auto 1fr;
  column-gap: 7px;
  padding: 16px 20px;
}
.ov-queue a:hover {
  background: #f2f5f9;
}
.ov-queue-count {
  color: #293951;
  font-size: 22px;
  font-weight: 500;
  line-height: 1;
}
.ov-queue-label {
  color: #738096;
  font-size: 12px;
}
.ov-queue strong {
  grid-column: 1 / -1;
  margin-top: 9px;
  color: #354359;
  font-size: 13px;
  font-weight: 500;
  line-height: 1.6;
}
.ov-queue-grade {
  grid-column: 1 / -1;
  display: flex;
  justify-content: space-between;
  margin-top: 8px;
  color: #6d7a8f;
  font-size: 12px;
}
.ov-queue li:first-child .ov-queue-grade {
  color: var(--tone-high);
}
.ov-gap-section {
  padding: 21px 20px;
}
.ov-gap-section + .ov-gap-section {
  border-top: 1px solid #e4e8ef;
}
.ov-gap-section h3 {
  display: flex;
  align-items: center;
  gap: 7px;
  color: #3c4b63;
  font-size: 13px;
  font-weight: 600;
}
.ov-gap-section h3 > span {
  margin-left: auto;
  color: #768399;
  font-size: 12px;
  font-weight: 400;
}
.ov-gap-section ul {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 13px;
}
.ov-gap-section li {
  padding: 3px 7px;
  border-radius: 3px;
  background: #edf0f5;
  color: #596a84;
  font-size: 12px;
}
.ov-gap-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-top: 15px;
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--primary);
  font-size: 13px;
  cursor: pointer;
}
.ov-tasks {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  margin-top: 13px;
}
.ov-tasks > div {
  display: flex;
  flex-direction: column-reverse;
  gap: 5px;
}
.ov-tasks dt {
  color: #697a92;
  font-size: 12px;
}
.ov-tasks dd {
  margin: 0;
  color: #304159;
  font-size: 24px;
}
.ov-running {
  margin-top: 14px;
  padding-top: 13px;
  border-top: 1px solid #e5eaf1;
  color: #708097;
  font-size: 12px;
  line-height: 1.6;
}

/* 面板通用 */
.ov-panel-h {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 55px;
  padding: 14px 20px;
  border-bottom: 1px solid #e6e9ee;
}
.ov-panel-h h2 {
  color: #1a263b;
  font-size: 15px;
  font-weight: 600;
  white-space: nowrap;
}
.ov-panel-h > span {
  color: #657287;
  font-size: 13px;
}
.ov-panel-h .ov-mx-legend {
  margin-left: auto;
  color: #657287;
  font-size: 12px;
}

/* 风险分布 + 智能体近况 */
.ov-ops {
  display: grid;
  grid-template-columns: minmax(0, 1.65fr) minmax(310px, 1fr);
  gap: 22px;
}
.ov-risk-dist {
  display: grid;
  grid-template-columns: 1.18fr 1fr;
  gap: 35px;
  padding: 16px 20px 14px;
}
.ov-risk-dist h3 {
  margin-bottom: 19px;
  color: #3d4e67;
  font-size: 13px;
  font-weight: 500;
}
.ov-risk-dist li {
  display: grid;
  grid-template-columns: 105px minmax(40px, 1fr) 20px;
  align-items: center;
  gap: 10px;
  min-height: 35px;
}
.ov-risk-dist li > b {
  color: #334158;
  font-size: 13px;
  text-align: right;
}
.ov-track {
  display: block;
  height: 5px;
  background: #edf1f5;
}
.ov-track > i {
  display: block;
  height: 5px;
  background: var(--tone-pending-solid);
}
.ov-track > i.high {
  background: var(--tone-high-solid);
}
.ov-track > i.suspect {
  background: var(--tone-suspect-solid);
}
.ov-track > i.watch {
  background: var(--tone-watch-solid);
}
.ov-track > i.ok {
  background: var(--tone-ok-solid);
}
.ov-risk-line {
  display: grid;
  grid-template-columns: 68px 1fr;
  gap: 15px;
  align-items: center;
  margin: 12px 0 20px;
}
.ov-risk-line > span:first-child {
  font-size: 13px;
  color: #3d4e67;
}
.ov-stackbar {
  display: flex;
  height: 15px;
  overflow: hidden;
  background: #edf1f5;
}
.ov-stackbar i {
  display: block;
  height: 100%;
}
.ov-stackbar i.high {
  background: var(--tone-high-solid);
}
.ov-stackbar i.suspect {
  background: var(--tone-suspect-solid);
}
.ov-stackbar i.watch {
  background: var(--tone-watch-solid);
}
.ov-stackbar i.ok {
  background: var(--tone-ok-solid);
}
.ov-risk-vals {
  grid-column: 1 / -1;
  display: flex;
  flex-wrap: wrap;
  gap: 15px;
  margin-top: 10px;
}
.ov-risk-vals > span {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: #6b7a90;
  font-size: 12px;
}
.ov-dot {
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
}
.ov-dot.high {
  background: var(--tone-high-solid);
}
.ov-dot.suspect {
  background: var(--tone-suspect-solid);
}
.ov-dot.watch {
  background: var(--tone-watch-solid);
}
.ov-dot.ok {
  background: var(--tone-ok-solid);
}
.ov-dot.none {
  background: var(--tone-pending-solid);
}
.ov-dist-detail {
  color: #69798e;
  font-size: 13px;
  line-height: 1.65;
}
.ov-agent-facts {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 21px 12px;
  padding: 21px 20px 16px;
}
.ov-agent-facts dt {
  color: #65748a;
  font-size: 12px;
}
.ov-agent-facts dd {
  margin: 6px 0 0;
  color: #263a59;
  font-size: 27px;
}
.ov-agent-facts small {
  margin-left: 4px;
  color: #738298;
  font-size: 12px;
  font-weight: 400;
}
.ov-agent-status {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 0 20px;
}
.ov-agent-status > span {
  padding: 4px 8px;
  border: 1px solid #dce4ed;
  border-radius: 3px;
  background: #f8fafc;
  color: #566b89;
  font-size: 12px;
}
.ov-agent-boundary {
  margin: 15px 20px 18px;
  padding-top: 13px;
  border-top: 1px solid #e7ecf2;
  color: #728096;
  font-size: 12px;
  line-height: 1.65;
}

/* 特征命中 */
.ov-evidence {
  display: grid;
  grid-template-columns: minmax(0, 0.95fr) minmax(0, 1.05fr);
  gap: 22px;
}
.ov-traits {
  display: grid;
  gap: 2px;
  padding: 12px 20px 10px;
}
.ov-traits li {
  display: grid;
  grid-template-columns: 96px minmax(70px, 1fr) 24px;
  align-items: center;
  gap: 14px;
  min-height: 20px;
  font-size: 12px;
}
.ov-trait-name {
  color: #526078;
}
.ov-trait-track {
  display: block;
  height: 5px;
  overflow: hidden;
  background: #eef0f4;
}
.ov-trait-track > i {
  display: block;
  height: 5px;
  background: #476c9f;
}
.ov-traits b {
  color: #536178;
  font-size: 12px;
  font-weight: 500;
  text-align: right;
}

/* 矩阵 */
.ov-mx-wrap {
  padding: 7px 20px 18px;
  overflow-x: auto;
}
.ov-mx {
  width: 100%;
  border-collapse: separate;
  border-spacing: 3px;
  table-layout: fixed;
}
.ov-mx th {
  padding: 6px 3px;
  color: #657287;
  font-size: 12px;
  font-weight: 500;
  text-align: center;
  white-space: nowrap;
}
.ov-mx th.p {
  width: 260px;
  padding-left: 6px;
  color: #172035;
  text-align: left;
}
.ov-mx th.p span {
  display: block;
  overflow: hidden;
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ov-mx td {
  height: 32px;
  border-radius: 3px;
  background: var(--muted);
  color: var(--muted-foreground);
  font-size: 13px;
  font-weight: 600;
  text-align: center;
}
.ov-mx td.c1 {
  background: #eef3fc;
  color: #3b5fa8;
}
.ov-mx td.c2 {
  background: #dbe6fa;
  color: #26478e;
}
.ov-mx td.c3 {
  background: #b7cdf3;
  color: #183a78;
}
.ov-mx td.c4 {
  background: #345fd0;
  color: #fff;
}
.ov-mx td.na {
  background: repeating-linear-gradient(135deg, #fff 0 4px, #e5e9ee 4px 8px);
}
.ov-mx-note {
  margin-top: 12px;
  color: #6e7c91;
  font-size: 12px;
}
.ov-mx-note a {
  margin-left: 6px;
  color: var(--primary);
  font-weight: 500;
}

/* 最近完成 */
.ov-recent-wrap {
  overflow-x: auto;
}
.ov-recent {
  width: 100%;
  border-collapse: collapse;
}
.ov-recent th {
  height: 40px;
  padding: 0 20px;
  background: #f8f9fb;
  color: #647187;
  font-size: 12px;
  font-weight: 500;
  text-align: left;
  white-space: nowrap;
}
.ov-recent td {
  padding: 16px 20px;
  border-top: 1px solid #e9ecf1;
  font-size: 13px;
}
.ov-recent td.strong {
  font-weight: 500;
}
.ov-recent td.r {
  text-align: right;
}
.ov-recent td.mut {
  color: #6b7a90;
}

@media (max-width: 1500px) {
  .ov-workbench {
    grid-template-columns: minmax(0, 1fr) 292px;
  }
  .ov-projects th:nth-child(2) {
    width: 122px;
  }
  .ov-stats > div {
    width: 121px;
    padding-left: 20px;
  }
  .ov-ops {
    grid-template-columns: minmax(0, 1.6fr) minmax(280px, 1fr);
  }
  .ov-risk-dist {
    gap: 16px;
    padding: 18px 14px;
  }
  .ov-risk-dist li {
    grid-template-columns: 100px 1fr 16px;
    gap: 7px;
  }
}
@media (max-width: 1200px) {
  .ov-ops {
    grid-template-columns: 1fr;
  }
  .ov-evidence {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 1100px) {
  .ov-workbench {
    grid-template-columns: 1fr;
  }
  .ov-wb-side {
    border-top: 1px solid #dfe4ec;
    border-left: 0;
  }
  .ov-queue {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .ov-stats {
    flex-wrap: wrap;
    row-gap: 18px;
  }
  .ov-stats > p {
    width: 100%;
    margin-left: 0;
    padding-left: 0;
    border-left: 0;
  }
}
@media (max-width: 700px) {
  .ov-risk-dist {
    grid-template-columns: 1fr;
  }
  .ov-queue {
    grid-template-columns: 1fr;
  }
}
</style>
