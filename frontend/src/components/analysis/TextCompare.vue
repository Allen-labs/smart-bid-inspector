<script setup lang="ts">
/**
 * 文本比对：把这一组里成对的相似段落左右并排，左边一家、右边一家，高亮相同的部分。
 * 只取正文形态且成对的证据；没有成对段落时如实说明。
 */
import { computed } from 'vue'

import { CATEGORY_NAME } from '@/lib/grades'
import type { Evidence, RelationGroup } from '@/lib/types/analysis'

const props = defineProps<{ group: RelationGroup }>()

interface Segment {
  text: string
  same: boolean
}

interface Pair {
  id: string
  title: string
  category: string
  left: Evidence
  right: Evidence
  /** 相同部分的字数 */
  sameCount: number
  leftSegments: Segment[]
  rightSegments: Segment[]
}

/** 两段文字的相同部分：最长公共前缀加最长公共后缀，中间按原样保留 */
function commonRange(a: string, b: string): [number, number] | null {
  const n = Math.min(a.length, b.length)
  let prefix = 0
  while (prefix < n && a[prefix] === b[prefix]) prefix += 1
  let suffix = 0
  while (suffix < n - prefix && a[a.length - 1 - suffix] === b[b.length - 1 - suffix]) suffix += 1
  if (prefix + suffix === 0) return null
  return [prefix, a.length - suffix]
}

function segmentsOf(text: string, range: [number, number] | null): Segment[] {
  if (!range) return [{ text, same: false }]
  const [start, end] = range
  const out: Segment[] = []
  if (start > 0) out.push({ text: text.slice(0, start), same: false })
  out.push({ text: text.slice(start, end), same: true })
  if (end < text.length) out.push({ text: text.slice(end), same: false })
  return out
}

const pairs = computed<Pair[]>(() => {
  const out: Pair[] = []
  for (const clue of props.group.clues) {
    const texts = clue.evidence.filter((evidence) => evidence.kind === 'text' && evidence.page?.kind === 'text')
    if (texts.length < 2) continue
    const [left, right] = [texts[0]!, texts[1]!]
    const range = commonRange(left.quote, right.quote)
    out.push({
      id: clue.id,
      title: clue.title,
      category: CATEGORY_NAME[clue.category],
      left,
      right,
      sameCount: range ? range[1] - range[0] : 0,
      leftSegments: segmentsOf(left.quote, range),
      rightSegments: segmentsOf(right.quote, range),
    })
  }
  return out
})
</script>

<template>
  <div class="flex flex-col gap-5" data-text-compare>
    <p v-if="!pairs.length" class="text-sm text-muted-foreground">这一组里没有成对的相似段落。</p>
    <section v-for="pair in pairs" :key="pair.id">
      <header class="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h4 class="text-sm font-semibold text-foreground">{{ pair.title }}</h4>
        <span class="inline-flex items-center rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">{{ pair.category }}</span>
        <span class="num text-xs text-muted-foreground">相同 {{ pair.sameCount }} 字</span>
      </header>
      <div class="mt-2 grid gap-2.5 lg:grid-cols-2">
        <figure
          v-for="side in [
            { evidence: pair.left, segments: pair.leftSegments },
            { evidence: pair.right, segments: pair.rightSegments },
          ]"
          :key="side.evidence.id"
          class="min-w-0 rounded-md border border-border bg-muted/30 p-3"
        >
          <figcaption class="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted-foreground">
            <span class="num font-medium tracking-[0.06em] text-foreground">{{ side.evidence.id }}</span>
            <span class="truncate text-foreground">{{ side.evidence.bidder_name ?? side.evidence.file_name }}</span>
            <span class="shrink-0">{{ side.evidence.locator }}</span>
          </figcaption>
          <p class="mt-2 text-sm leading-[1.8] text-foreground">
            <template v-for="(segment, index) in side.segments" :key="index">
              <mark
                v-if="segment.same"
                class="rounded-xs bg-signal/15 px-0.5 outline outline-1 outline-signal/60"
              >{{ segment.text }}</mark>
              <template v-else>{{ segment.text }}</template>
            </template>
          </p>
        </figure>
      </div>
    </section>
  </div>
</template>
