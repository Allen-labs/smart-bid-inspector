<script setup lang="ts">
/**
 * 关联组的证据地图：上面是参与这一组的投标人与共同线索数，下面按问题类型归纳原件证据摘录。
 * 点任意一行跳到对应线索；点“查看依据”打开该线索的完整证据与复核抽屉。
 */
import { computed } from 'vue'

import { categoryLabel } from '@/lib/grades'
import { shortNames } from '@/lib/names'
import type { Clue, RelationGroup } from '@/lib/types/analysis'

const props = defineProps<{ group: RelationGroup }>()
const emit = defineEmits<{ clue: [clueId: string] }>()

const shortOf = computed(() => {
  const nodes = props.group.bidder_ids.map((id, index) => ({ id, label: props.group.bidder_names[index] ?? id }))
  return shortNames(nodes)
})

const categories = computed(() => {
  const map = new Map<string, Clue[]>()
  for (const clue of props.group.clues) {
    const name = categoryLabel(clue.category)
    const list = map.get(name) ?? []
    list.push(clue)
    map.set(name, list)
  }
  return [...map.entries()].map(([name, clues]) => ({
    name,
    count: clues.length,
    quote: (clues[0]?.evidence[0]?.quote ?? clues[0]?.title ?? '').replace(/\s+/g, ' ').trim(),
    clueId: clues[0]!.id,
  }))
})

const parties = computed(() =>
  props.group.bidder_ids.map((id) => ({ id, short: shortOf.value[id] ?? id, full: props.group.bidder_names[props.group.bidder_ids.indexOf(id)] ?? id })),
)
</script>

<template>
  <div class="evidence-map">
    <div class="parties" :class="parties.length > 2 ? 'multi' : ''">
      <template v-if="parties.length > 2">
        <div v-for="(party, index) in parties" :key="party.id" class="party">
          <span>投标人 {{ index + 1 }}</span>
          <b :title="party.full">{{ party.short }}</b>
        </div>
        <div class="connection multi-connection">
          <strong class="num">{{ group.clue_count }}<small>条组内线索</small></strong>
        </div>
      </template>
      <template v-else>
        <div class="party">
          <span>投标人</span>
          <b :title="parties[0]?.full">{{ parties[0]?.short }}</b>
        </div>
        <div class="connection">
          <i aria-hidden="true" />
          <strong class="num">{{ group.clue_count }}<small>条共同线索</small></strong>
          <i aria-hidden="true" />
        </div>
        <div class="party">
          <span>投标人</span>
          <b :title="parties[1]?.full">{{ parties[1]?.short }}</b>
        </div>
      </template>
    </div>

    <div class="rows">
      <div class="row row-head">
        <span>问题类型</span>
        <span>原件证据摘录</span>
        <span>线索数</span>
      </div>
      <button
        v-for="row in categories"
        :key="row.name"
        type="button"
        class="row row-body"
        :class="group.grade === '重点核查' ? 'strong' : ''"
        :title="row.quote"
        @click="emit('clue', row.clueId)"
      >
        <b class="type">{{ row.name }}</b>
        <span class="quote">{{ row.quote }}</span>
        <strong class="count num">{{ row.count }}</strong>
      </button>
    </div>
    <p class="caption">
      {{ parties.length > 2 ? '多家投标人按组内线索归纳，具体主体与对象以每条线索为准' : '类别按共同命中归纳，原件保持不变' }}；点一行跳到对应线索
    </p>
  </div>
</template>

<style scoped>
.evidence-map {
  margin: 0 22px;
  overflow: hidden;
  background: #fff;
  border: 1px solid #dfe5ee;
  border-radius: 8px;
}
.parties {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 140px minmax(0, 1fr);
  gap: 20px;
  align-items: center;
  padding: 15px 20px;
  border-bottom: 1px solid #e3e8ef;
  background: #f8fafc;
}
.parties.multi {
  grid-template-columns: repeat(3, minmax(0, 1fr)) 112px;
  gap: 12px;
}
.party {
  min-width: 0;
  text-align: center;
}
.party span {
  display: block;
  color: #738198;
  font-size: 12px;
}
.party b {
  display: block;
  margin-top: 3px;
  overflow-wrap: anywhere;
  color: #25364f;
  font-size: 15px;
  font-weight: 600;
}
.connection {
  display: flex;
  align-items: center;
  gap: 10px;
}
.connection i {
  flex: 1;
  height: 2px;
  background: #d7e0eb;
}
.connection strong {
  display: flex;
  flex-direction: column;
  align-items: center;
  color: #243c62;
  font-size: 22px;
  font-weight: 500;
  line-height: 1.2;
}
.connection small {
  margin-top: 4px;
  color: #6e7f9a;
  font-size: 12px;
  font-weight: 400;
  white-space: nowrap;
}
.connection.multi-connection strong {
  font-size: 20px;
}
.rows {
  padding: 0 22px;
}
.row {
  display: grid;
  grid-template-columns: 120px minmax(0, 1fr) 54px;
  gap: 18px;
  align-items: center;
  width: 100%;
  min-height: 43px;
  padding: 9px 10px;
  border: 0;
  border-bottom: 1px solid #e8edf3;
  background: transparent;
  text-align: left;
}
.row-head {
  min-height: 30px;
  padding-top: 6px;
  padding-bottom: 6px;
  color: #6d7c94;
  font-size: 12px;
}
.row-body {
  cursor: pointer;
  transition: background 0.15s ease;
}
.row-body:hover {
  background: #f8faff;
}
.type {
  color: #273b59;
  font-size: 13px;
  font-weight: 500;
}
.quote {
  overflow: hidden;
  color: #536984;
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.count {
  color: #334764;
  font-size: 16px;
  font-weight: 500;
  text-align: right;
}
.count::after {
  content: ' 条';
  color: #76869e;
  font-size: 12px;
  font-weight: 400;
}
.row-body.strong .type,
.row-body.strong .count {
  color: var(--tone-high);
}
.caption {
  padding: 10px 28px 12px;
  background: #fff;
  color: #74839b;
  font-size: 12px;
}
@media (max-width: 750px) {
  .evidence-map {
    margin: 0 14px;
  }
  .parties,
  .parties.multi {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
    padding: 12px;
  }
  .parties.multi .multi-connection {
    grid-column: 1 / -1;
  }
  .row {
    grid-template-columns: 90px minmax(0, 1fr) 40px;
    gap: 10px;
  }
}
</style>
