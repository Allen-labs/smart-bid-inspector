<script setup lang="ts">
import { CircleAlert, RefreshCw } from '@lucide/vue'

import { Button } from '@/components/ui/button'
import { errorText } from '@/lib/api'

defineProps<{ error: unknown }>()
defineEmits<{ retry: [] }>()
</script>

<template>
  <div
    role="alert"
    class="mb-4 flex items-center justify-between gap-4 rounded-lg border border-grade-high-border bg-grade-high-bg px-4 py-3 text-sm text-grade-high"
  >
    <div class="flex min-w-0 items-start gap-2">
      <CircleAlert class="mt-0.5 size-4 shrink-0" :stroke-width="1.5" aria-hidden="true" />
      <span>{{ errorText(error) }}</span>
    </div>
    <Button
      variant="outline"
      size="sm"
      class="shrink-0 border-grade-high-border bg-card text-grade-high hover:bg-grade-high-bg hover:text-grade-high"
      @click="$emit('retry')"
    >
      <RefreshCw :size="16" :stroke-width="1.5" />
      重试
    </Button>
  </div>
</template>
