<script setup lang="ts">
import { LoaderCircle, RefreshCw } from '@lucide/vue'
import { computed } from 'vue'

import EmptyState from '@/components/common/EmptyState.vue'
import TechNote from '@/components/wizard/TechNote.vue'
import { Button } from '@/components/ui/button'
import { START_HINT, errorText } from '@/lib/api'

// 后端还没就绪：显示“正在启动”与预计时间，给一个重试，不出报错页。
const props = withDefaults(defineProps<{ error?: unknown; retrying?: boolean }>(), { retrying: false })
defineEmits<{ retry: [] }>()

const detail = computed(() => {
  const text = errorText(props.error)
  return text || '慧眼识标还没有就绪，请稍后再试。'
})
</script>

<template>
  <section class="rounded-lg border border-border bg-card shadow-card">
    <EmptyState
      :icon="LoaderCircle"
      title="正在启动"
      description="慧眼识标还没有就绪。刚启动时数据库恢复大约需要一分钟，这段时间里页面会自己重试；也可以现在点一下重试。"
    >
      <p class="max-w-[480px] text-xs leading-[1.6] text-muted-foreground">{{ detail }}</p>
      <Button :disabled="retrying" @click="$emit('retry')">
        <RefreshCw :size="16" :stroke-width="1.75" :class="retrying ? 'animate-spin' : ''" />
        {{ retrying ? '重试中…' : '重试' }}
      </Button>
      <TechNote>
        <p>{{ START_HINT }}</p>
        <p>启动窗口里会打印进度；看到“服务已就绪”后再刷新页面。</p>
      </TechNote>
    </EmptyState>
  </section>
</template>
