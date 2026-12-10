<script setup lang="ts">
/**
 * 项目全景表：每个项目一行——项目名（行业 / 归口）、状态、风险等级、线索数、待复核、
 * 待补数据、最近分析时间，操作列“看分析”。按最近分析时间从近到远排，没分析过的排最后。
 * 风险等级筛选来自风险等级分布的点击，外层持有状态；筛完为空给“查看全部”。
 */
import { X } from '@lucide/vue'
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import GradeBadge from '@/components/common/GradeBadge.vue'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { JURISDICTIONS, formatTime } from '@/lib/format'
import { PROJECT_STATUS, gradeTone } from '@/lib/grades'
import type { Jurisdiction } from '@/lib/types/project'
import type { OverviewProjectRow, OverviewProjectStatus } from '@/lib/types/overview'

const props = defineProps<{ projects: OverviewProjectRow[]; gradeFilter: string | null }>()
const emit = defineEmits<{ clearFilter: [] }>()

/**
 * 行业键的展示名对照：库里的项目用这套键，名字与全站行业说法一致；
 * 接口给了别的键或没给时按“—”显示，不猜。
 */
const INDUSTRY_LABEL: Record<string, string> = {
  lighting: '照明设施养护',
  it: '信息技术设备',
  it_equipment: '信息技术设备',
  property: '物业服务',
  property_service: '物业服务',
  construction: '工程修缮',
  repair_works: '工程修缮',
}
const industryLabel = (row: { industry: string | null; industry_name?: string | null }): string => row.industry_name || (row.industry && INDUSTRY_LABEL[row.industry]) || '—'
const jurisdictionLabel = (key: string | null): string => (key && JURISDICTIONS[key as Jurisdiction]) || '—'

/** 状态：圆点与文字的颜色，与项目列表页同一套语义 */
const STATUS_DOT: Record<OverviewProjectStatus, string> = {
  running: 'bg-primary animate-pulse',
  reviewing: 'bg-grade-suspect-solid',
  done: 'bg-grade-ok-solid',
  preparing: 'bg-grade-pending-solid',
}
const STATUS_TEXT: Record<OverviewProjectStatus, string> = {
  running: 'text-primary font-medium',
  reviewing: 'text-grade-suspect font-medium',
  done: 'text-grade-ok',
  preparing: 'text-muted-foreground',
}

/** 行首引导条的颜色：按最终等级；已完成的干净项目用绿 */
const EDGE: Record<string, string> = {
  high: 'bg-grade-high-solid',
  suspect: 'bg-grade-suspect-solid',
  watch: 'bg-grade-watch-solid',
  ok: 'bg-grade-ok-solid',
  pending: 'bg-grade-pending-solid',
}
const gradeEdge = (grade: string | null): string => EDGE[gradeTone(grade)] ?? EDGE.pending

/** 按最近分析时间从近到远；没分析过的排最后 */
const sorted = computed(() =>
  [...props.projects].sort((a, b) => (b.last_analysis_at ?? '').localeCompare(a.last_analysis_at ?? '')),
)
const visible = computed(() =>
  props.gradeFilter ? sorted.value.filter((item) => item.grade === props.gradeFilter) : sorted.value,
)

/** 待补数据：前两项 + “等 N 项”；整份清单放悬停说明里 */
const gapsText = (row: OverviewProjectRow): string => {
  if (!row.gaps.length) return ''
  const head = row.gaps.slice(0, 2).join('、')
  return row.gaps.length > 2 ? `${head} 等 ${row.gaps.length} 项` : head
}
</script>

<template>
  <div>
    <!-- 筛选提示：来自风险等级分布的点击，点叉取消 -->
    <div v-if="gradeFilter" class="mb-3 flex items-center gap-2">
      <button
        type="button"
        class="inline-flex items-center gap-1.5 rounded-full border border-primary/30 bg-primary-soft px-2.5 py-1 text-xs font-medium text-primary transition-colors duration-150 hover:bg-primary/10"
        title="取消筛选，查看全部项目"
        @click="emit('clearFilter')"
      >
        只看{{ gradeFilter }}
        <X :size="12" :stroke-width="1.75" aria-hidden="true" />
      </button>
      <span class="num text-xs text-muted-foreground">{{ visible.length }} 个项目</span>
    </div>

    <div v-if="!visible.length" class="flex flex-col items-center gap-2 py-10 text-center">
      <p class="text-sm text-muted-foreground">没有{{ gradeFilter ? `最近分析结论为${gradeFilter}` : '' }}的项目</p>
      <button
        v-if="gradeFilter"
        type="button"
        class="text-[13px] font-medium text-primary transition-colors duration-150 hover:text-primary/80"
        @click="emit('clearFilter')"
      >
        查看全部项目
      </button>
    </div>

    <Table v-else>
      <TableCaption class="sr-only">项目全景</TableCaption>
      <TableHeader>
        <TableRow class="bg-muted/50 hover:bg-muted/50">
          <TableHead scope="col" class="pl-5">项目</TableHead>
          <TableHead scope="col" class="w-24">状态</TableHead>
          <TableHead scope="col" class="w-32">风险等级</TableHead>
          <TableHead scope="col" class="w-16 text-right">线索</TableHead>
          <TableHead scope="col" class="w-16 text-right">待复核</TableHead>
          <TableHead scope="col" class="w-52">待补数据</TableHead>
          <TableHead scope="col" class="w-28">最近分析</TableHead>
          <TableHead scope="col" class="w-20 pr-5 text-right">操作</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        <TableRow v-for="row in visible" :key="row.id" class="group h-14 transition-colors duration-150 hover:bg-muted/60">
          <TableCell class="relative max-w-0 pl-5">
            <!-- 行首的风险色引导条：让“哪几行最要紧”在扫视时先跳出来 -->
            <span class="absolute inset-y-2 left-0 w-[3px] rounded-full" :class="EDGE[row.status === 'done' ? 'ok' : gradeEdge(row.grade)]" aria-hidden="true" />
            <RouterLink
              :to="`/projects/${row.id}/analysis`"
              class="block truncate font-medium text-foreground transition-colors duration-150 group-hover:text-primary"
              :title="row.name"
            >
              {{ row.name }}
            </RouterLink>
            <p class="mt-0.5 truncate text-xs text-muted-foreground">
              {{ [industryLabel(row), jurisdictionLabel(row.jurisdiction)].join(' / ') }}
            </p>
          </TableCell>
          <TableCell>
            <span :class="['inline-flex items-center gap-1.5 text-[13px]', STATUS_TEXT[row.status]]">
              <span :class="['size-1.5 shrink-0 rounded-full', STATUS_DOT[row.status]]" aria-hidden="true" />
              {{ PROJECT_STATUS[row.status] }}
            </span>
          </TableCell>
          <TableCell>
            <GradeBadge :grade="row.grade" />
          </TableCell>
          <TableCell class="text-right text-[13px] font-medium tabular-nums text-foreground">{{ row.clue_count }}</TableCell>
          <TableCell class="text-right text-[13px] tabular-nums" :class="row.pending_count ? 'text-grade-suspect' : 'text-muted-foreground'">
            {{ row.pending_count }}
          </TableCell>
          <TableCell class="text-[13px]">
            <span v-if="gapsText(row)" class="block truncate text-muted-foreground" :title="row.gaps.join('、')">{{ gapsText(row) }}</span>
            <span v-else class="inline-flex items-center rounded-full bg-grade-ok-bg px-2 py-px text-xs font-medium text-grade-ok">已查全</span>
          </TableCell>
          <TableCell class="text-[13px] tabular-nums text-muted-foreground">
            {{ row.last_analysis_at ? formatTime(row.last_analysis_at) : '还没分析' }}
          </TableCell>
          <TableCell class="pr-5 text-right">
            <RouterLink
              :to="`/projects/${row.id}/analysis`"
              class="inline-flex items-center text-[13px] font-medium text-primary transition-colors duration-150 hover:text-primary/80"
            >
              看分析
            </RouterLink>
          </TableCell>
        </TableRow>
      </TableBody>
    </Table>
  </div>
</template>
