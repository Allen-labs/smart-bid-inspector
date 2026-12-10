<script setup lang="ts">
/**
 * 实体关系：把项目里的公司、人员、账户、设备、地址连成一张图，回答“这几家是什么关系”。
 *
 * 与规则库、知识库的分工写在页头：
 * 规则库说“这条规则命中没有”，知识库说“依据是什么”，这里说“谁和谁有关系、被什么连起来”。
 *
 * 图存储用 Kuzu（嵌入式图库），连通块与度中心性用 NetworkX 算，
 * 公司名归并用 rapidfuzz 的相似度——都不是自己手写的图逻辑。
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/vue-query'
import { CircleAlert, GitBranch, LoaderCircle, RefreshCw, Search } from '@lucide/vue'
import { computed, ref } from 'vue'
import { toast } from 'vue-sonner'

import EmptyState from '@/components/common/EmptyState.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import RelationGraphView from '@/components/viz/RelationGraph.vue'
import { useAuth } from '@/composables/useAuth'
import { errorText } from '@/lib/api'
import { api } from '@/lib/api'
import { analysisSource, isFixtureProject } from '@/lib/data'
import { CATEGORY_NAME, gradeWeight } from '@/lib/grades'
import type { CategoryKey, RelationGraph, RiskGrade } from '@/lib/types/analysis'

interface GraphEntity {
  id: string
  name: string
  kind: string
  kind_label: string
  origin: string
  degree: number
  component: number
}

interface GraphRelation {
  source: string
  source_name: string
  target: string
  target_name: string
  kind: string
  label: string
  grade: string
  fact: string
  count: number
}

interface GraphData {
  found: boolean
  entities: GraphEntity[]
  relations: GraphRelation[]
  components: number
  note: string
}

/** 实体服务推出来的关系线索：被同一主体连起来的多家投标人 */
interface EntityClue {
  id: string
  companies: string[]
  grade: string
  bridges: Record<string, string[]>
  bridge_detail?: Array<{ kind: string; name: string; companies: string[] }>
  reason: string
  next_step: string
}

const props = defineProps<{ projectId: string }>()
const queryClient = useQueryClient()
const auth = useAuth()
const canConfigure = computed(() => auth.has('project.configure'))

/** 内置项目没有库里的项目行，走最近一次分析里的关系图；真实项目走实体服务 */
const isFixture = isFixtureProject(props.projectId)

const subject = ref('')

const graphQuery = useQuery({
  queryKey: ['entities', 'graph', props.projectId, subject.value],
  queryFn: () =>
    api<GraphData>(
      `/projects/${props.projectId}/entities/graph${subject.value.trim() ? `?subject=${encodeURIComponent(subject.value.trim())}` : ''}`,
    ),
  enabled: !isFixture,
  retry: false,
})

const fixtureQuery = useQuery({
  queryKey: ['entities', 'fixture', props.projectId],
  queryFn: async () => {
    const result = await analysisSource.getAnalysis(props.projectId).catch(() => null)
    return result?.graph ?? null
  },
  enabled: isFixture,
  retry: false,
})

const cluesQuery = useQuery({
  queryKey: ['entities', 'clues', props.projectId],
  queryFn: () => api<{ items: EntityClue[]; total: number; note: string }>(`/projects/${props.projectId}/entities/clues`),
  enabled: !isFixture,
  retry: false,
})

const clues = computed<EntityClue[]>(() => cluesQuery.data.value?.items ?? [])

const FIXTURE_KIND: Record<string, string> = {
  bidder: '投标人',
  person: '人员',
  price: '报价',
  history: '历史项目',
}

/** 夹具把电话画成 person、把账户画成 price，分组时按标签认回来，免得“人员”里躺着手机号 */
function fixtureKindLabel(kind: string, label: string): string {
  if (kind === 'person' && /^\d[\d\s-]{6,}$/.test(label)) return '电话'
  if (kind === 'price' && label.startsWith('账户')) return '账户'
  return FIXTURE_KIND[kind] ?? kind
}

/** 把分析里的关系图折成与实体服务同一种形状，下面的列表与分组不用写两套 */
const fixtureGraph = computed<GraphData | null>(() => {
  const graph = fixtureQuery.data.value
  if (!graph) return null
  const wanted = subject.value.trim()
  const nodeName = new Map(graph.nodes.map((node) => [node.id, node.label]))
  const degree = new Map<string, number>()
  for (const edge of graph.edges) {
    degree.set(edge.source, (degree.get(edge.source) ?? 0) + 1)
    degree.set(edge.target, (degree.get(edge.target) ?? 0) + 1)
  }
  // 搜索按后端同样的口径做：先找命中主体，再把它一跳以内的邻居一起带上
  const starts = new Set(
    graph.nodes.filter((node) => !wanted || node.label.includes(wanted)).map((node) => node.id),
  )
  const keep = new Set(starts)
  if (wanted) {
    for (const edge of graph.edges) {
      if (starts.has(edge.source)) keep.add(edge.target)
      if (starts.has(edge.target)) keep.add(edge.source)
    }
  }
  const entities: GraphEntity[] = graph.nodes
    .filter((node) => keep.has(node.id))
    .map((node) => ({
      id: node.id,
      name: node.label,
      kind: node.kind,
      kind_label: fixtureKindLabel(node.kind, node.label),
      origin: node.sub ?? '',
      degree: degree.get(node.id) ?? 0,
      component: 1,
    }))
  const relations: GraphRelation[] = graph.edges
    .filter((edge) => keep.has(edge.source) && keep.has(edge.target))
    .map((edge) => ({
      source: edge.source,
      source_name: nodeName.get(edge.source) ?? edge.source,
      target: edge.target,
      target_name: nodeName.get(edge.target) ?? edge.target,
      kind: edge.category,
      label: CATEGORY_NAME[edge.category] ?? edge.category,
      grade: edge.grade,
      fact: edge.evidence_ids.length ? `证据 ${edge.evidence_ids.join('、')}` : '由最近一次分析汇总',
      count: edge.count,
    }))
  if (wanted && !starts.size) {
    return {
      found: false,
      entities: [],
      relations: [],
      components: 0,
      note: `关系图里没有“${wanted}”；换个名字，或看下面的全部主体`,
    }
  }
  return {
    found: true,
    entities,
    relations,
    components: 1,
    note: wanted
      ? `“${wanted}”与它直接相连的主体；清空搜索框看全部。`
      : '这张图取自最近一次分析：节点是投标人与共同主体，连线是分析认定的关联特征。',
  }
})

const graph = computed(() => (isFixture ? fixtureGraph.value : graphQuery.data.value))
const entities = computed(() => graph.value?.entities ?? [])
const relations = computed(() => graph.value?.relations ?? [])

/** 实体类型 → 关系图的节点类型：企业画进外圈，人员、电话、账户等挂在中间 */
const NODE_KIND: Record<string, RelationGraph['nodes'][number]['kind']> = {
  company: 'bidder',
  person: 'person',
  phone: 'phone',
  account: 'price',
  device: 'price',
  address: 'price',
  project: 'history',
}
const EDGE_GRADE: Record<string, RiskGrade> = {
  重点核查: '重点核查',
  疑似异常: '疑似异常',
  一般关注: '一般关注',
}

/** 真实项目的实体图：接口给的是实体与关系清单，这里折成画图用的节点与边，页面不再只有文字列表 */
const liveRelationGraph = computed<RelationGraph | null>(() => {
  const data = graphQuery.data.value
  if (!data || !data.found || !data.relations.length) return null
  const byId = new Map(data.entities.map((entity) => [entity.id, entity]))
  const nodes = data.entities.map((entity) => ({
    id: entity.id,
    kind: NODE_KIND[entity.kind] ?? 'person',
    label: entity.name,
    grade: entity.kind === 'company' ? (EDGE_GRADE[relationsOf(entity.id)[0]?.grade ?? ''] ?? null) : null,
    // 企业节点下面不再重复“投标人”四个字：外圈本来就都是投标人
    sub: entity.kind === 'company' ? '' : entity.kind_label,
  }))
  function relationsOf(id: string) {
    return data!.relations.filter((relation) => relation.source === id || relation.target === id)
  }
  const edges: RelationGraph['edges'] = data.relations.map((relation, index) => {
    const grade = EDGE_GRADE[relation.grade] ?? '一般关注'
    return {
      id: `${relation.source}-${relation.target}-${index}`,
      source: byId.has(relation.source) ? relation.source : '',
      target: byId.has(relation.target) ? relation.target : '',
      clue_ids: [],
      evidence_ids: [],
      category: 'B6' as CategoryKey,
      // 图上不标条数：实体关系的条数在下面的清单里逐条写，标在线上反而压住节点
      count: 1,
      weight: gradeWeight(grade),
      grade,
    }
  }).filter((edge) => edge.source && edge.target)
  if (!edges.length) return null
  return { nodes, edges }
})

/** 内置项目用分析结果里的图；真实项目用实体服务折出来的图 */
const relationGraph = computed<RelationGraph | null>(() =>
  isFixture ? (fixtureQuery.data.value ?? null) : liveRelationGraph.value,
)

const rebuildMutation = useMutation({
  mutationFn: () => api<{ entities: number; relations: number; merged: number }>(`/projects/${props.projectId}/entities/rebuild`, { method: 'POST' }),
  onSuccess: (result) => {
    void queryClient.invalidateQueries({ queryKey: ['entities'] })
    toast.success(`已重建：${result.entities} 个实体、${result.relations} 条关系`, {
      description: result.merged ? `合并了 ${result.merged} 个同名主体` : undefined,
    })
  },
  onError: (error) => toast.error('重建失败', { description: errorText(error) }),
})

/** 按类型分组：企业、人员、账户、设备、地址…… */
const grouped = computed(() => {
  const map = new Map<string, GraphEntity[]>()
  for (const entity of entities.value) {
    const list = map.get(entity.kind_label) ?? []
    list.push(entity)
    map.set(entity.kind_label, list)
  }
  return [...map.entries()].map(([label, items]) => ({
    label,
    items: items.sort((a, b) => b.degree - a.degree),
  }))
})
</script>

<template>
  <div class="space-y-5">
    <!-- 三库分工：先讲清楚，避免混为一谈 -->
    <section class="panel px-5 py-4">
      <div class="grid gap-x-6 gap-y-3 sm:grid-cols-3">
        <div class="flex min-w-0 items-start gap-2.5">
          <GitBranch :size="15" :stroke-width="1.75" class="mt-0.5 shrink-0 text-primary" aria-hidden="true" />
          <div class="min-w-0">
            <p class="text-[13px] font-semibold text-foreground">实体关系（这里）</p>
            <p class="mt-1 text-xs leading-[1.65] text-muted-foreground">
              把公司、人员、账户、设备连成图，回答“这几家是什么关系、被哪个主体连起来”。
            </p>
          </div>
        </div>
        <RouterLink to="/rules" class="flex min-w-0 items-start gap-2.5 rounded-sm transition-colors hover:bg-muted/40">
          <span class="mt-0.5 shrink-0 text-muted-foreground">◆</span>
          <div class="min-w-0">
            <p class="text-[13px] font-semibold text-foreground">规则库</p>
            <p class="mt-1 text-xs leading-[1.65] text-muted-foreground">
              一条条可执行的比对规则，回答“这条规则命中没有”。
            </p>
          </div>
        </RouterLink>
        <RouterLink to="/knowledge" class="flex min-w-0 items-start gap-2.5 rounded-sm transition-colors hover:bg-muted/40">
          <span class="mt-0.5 shrink-0 text-muted-foreground">▤</span>
          <div class="min-w-0">
            <p class="text-[13px] font-semibold text-foreground">知识库</p>
            <p class="mt-1 text-xs leading-[1.65] text-muted-foreground">
              法规、案例、手法这类给人读的材料，回答“依据是什么”。
            </p>
          </div>
        </RouterLink>
      </div>
    </section>

    <!-- 操作 -->
    <div class="flex flex-wrap items-center gap-2">
      <div class="relative w-full sm:w-72">
        <Search :size="14" :stroke-width="1.75" class="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
        <Input v-model="subject" placeholder="查某个企业或人员，看它的关系网" class="h-9 pl-8 text-[13px]" />
      </div>
      <Button v-if="canConfigure && !isFixture" variant="outline" size="sm" :disabled="rebuildMutation.isPending.value" @click="rebuildMutation.mutate()">
        <LoaderCircle v-if="rebuildMutation.isPending.value" :size="14" :stroke-width="1.75" class="animate-spin" aria-hidden="true" />
        <RefreshCw v-else :size="14" :stroke-width="1.75" aria-hidden="true" />
        重建关系图
      </Button>
      <span v-if="graph && graph.found" class="ml-auto text-xs text-muted-foreground">
        {{ entities.length }} 个实体 · {{ relations.length }} 条关系 · {{ graph.components }} 个连通块
      </span>
    </div>

    <!-- 图区 -->
    <div v-if="isFixture ? fixtureQuery.isPending.value : graphQuery.isPending.value" class="space-y-2">
      <Skeleton v-for="index in 4" :key="index" class="h-16 w-full" />
    </div>

    <template v-else-if="graph">
      <EmptyState
        v-if="!graph.found"
        :icon="GitBranch"
        :title="`没有找到“${subject.trim()}”`"
        :description="graph.note || '换个名字，或先点「重建关系图」把当前材料与外部事实里的实体抽一遍。'"
      />

      <template v-else>
        <!-- 关系图：一眼看出哪几家被同一主体连起来 -->
        <section v-if="relationGraph && relationGraph.nodes.length" class="panel overflow-hidden">
          <RelationGraphView :graph="relationGraph" :height="420" />
        </section>

        <p v-if="graph.note" class="flex items-start gap-1.5 rounded-md border border-border bg-muted/50 px-3.5 py-2.5 text-xs leading-[1.65] text-muted-foreground">
          <CircleAlert :size="13" :stroke-width="1.75" class="mt-0.5 shrink-0" aria-hidden="true" />
          {{ graph.note }}
        </p>

        <!-- 关系线索：实体服务推出来的，按“哪几家被什么连起来”说清 -->
        <section v-if="!isFixture && clues.length" class="panel overflow-hidden">
          <header class="border-b border-border px-4 py-3">
            <h3 class="text-[13px] font-semibold text-foreground">关系线索</h3>
            <p class="mt-0.5 text-xs text-muted-foreground">被同一主体连起来的多家投标人；结构事实，待复核人确认</p>
          </header>
          <ul class="divide-y divide-border">
            <li v-for="clue in clues" :key="clue.id" class="px-4 py-3">
              <div class="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                <span class="text-[13px] font-medium text-foreground">{{ clue.companies.join('、') }}</span>
                <span
                  class="ml-auto rounded-full px-1.5 py-0.5 text-[12px]"
                  :class="clue.grade === '重点核查' ? 'bg-grade-high-bg text-grade-high' : clue.grade === '疑似异常' ? 'bg-grade-suspect-bg text-grade-suspect' : 'bg-muted text-muted-foreground'"
                >{{ clue.grade }}</span>
              </div>
              <p class="mt-1 text-xs leading-[1.65] text-foreground-2">{{ clue.reason }}</p>
              <p v-if="clue.next_step" class="mt-0.5 text-xs leading-[1.6] text-muted-foreground">{{ clue.next_step }}</p>
            </li>
          </ul>
        </section>

        <!-- 关系 -->
        <section v-if="relations.length" class="panel overflow-hidden">
          <header class="border-b border-border px-4 py-3">
            <h3 class="text-[13px] font-semibold text-foreground">关系</h3>
            <p class="mt-0.5 text-xs text-muted-foreground">每条关系都带出处：来自材料、外部事实还是某条线索</p>
          </header>
          <ul class="divide-y divide-border">
            <li v-for="(relation, index) in relations.slice(0, 40)" :key="index" class="px-4 py-2.5">
              <div class="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                <span class="text-[13px] font-medium text-foreground">{{ relation.source_name }}</span>
                <span class="inline-flex items-center gap-1 rounded-full border border-border bg-muted/60 px-2 py-0.5 text-[12px] text-foreground">
                  {{ relation.label }}<span v-if="relation.count > 1" class="num ml-0.5 text-muted-foreground">×{{ relation.count }}</span>
                </span>
                <span class="text-[13px] font-medium text-foreground">{{ relation.target_name }}</span>
                <span
                  v-if="relation.grade"
                  class="ml-auto rounded-full px-1.5 py-0.5 text-[12px]"
                  :class="relation.grade === '重点核查' ? 'bg-grade-high-bg text-grade-high' : relation.grade === '疑似异常' ? 'bg-grade-suspect-bg text-grade-suspect' : 'bg-muted text-muted-foreground'"
                >{{ relation.grade }}</span>
              </div>
              <p v-if="relation.fact" class="mt-0.5 text-xs leading-[1.6] text-muted-foreground">{{ relation.fact }}</p>
            </li>
          </ul>
          <p v-if="relations.length > 40" class="border-t border-border px-4 py-2 text-xs text-muted-foreground">
            还有 {{ relations.length - 40 }} 条，用上面的搜索框按主体收窄。
          </p>
        </section>

        <!-- 实体 -->
        <section class="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          <div v-for="group in grouped" :key="group.label" class="panel overflow-hidden">
            <header class="flex items-baseline justify-between border-b border-border px-4 py-2.5">
              <h3 class="text-[13px] font-semibold text-foreground">{{ group.label }}</h3>
              <span class="num text-xs text-muted-foreground">{{ group.items.length }}</span>
            </header>
            <ul class="divide-y divide-border">
              <li v-for="entity in group.items.slice(0, 10)" :key="entity.id" class="px-4 py-2">
                <div class="flex items-baseline justify-between gap-2">
                  <span class="min-w-0 truncate text-[13px] text-foreground" :title="entity.name">{{ entity.name }}</span>
                  <span v-if="entity.degree > 1" class="num shrink-0 text-xs text-primary">{{ entity.degree }} 条关系</span>
                </div>
                <p v-if="entity.origin" class="mt-0.5 truncate text-xs text-foreground-3" :title="entity.origin">{{ entity.origin }}</p>
              </li>
            </ul>
            <p v-if="group.items.length > 10" class="border-t border-border px-4 py-2 text-xs text-muted-foreground">
              还有 {{ group.items.length - 10 }} 个
            </p>
          </div>
        </section>
      </template>
    </template>

    <EmptyState
      v-else
      :icon="GitBranch"
      title="还没有关系图"
      description="这个项目还没有可用的分析结果。先做一次分析，或到材料里补齐投标人档案与检索平台取回的数据。"
    />

    <p class="text-xs leading-[1.6] text-muted-foreground">
      图上的关系是结构事实，不等于风险结论；要不要定等级，要结合线索与复核人的判断。
    </p>
  </div>
</template>
