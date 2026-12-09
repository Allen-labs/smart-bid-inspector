<script setup lang="ts">
import type { CheckboxRootProps } from 'reka-ui'
import type { HTMLAttributes } from 'vue'
import { passedProps } from '@/lib/props'
import { cn } from 'cn'
import { CheckboxIndicator, CheckboxRoot } from 'reka-ui'
import { Check } from '@lucide/vue'

// 复选框：列表多选（批量复核、选择投标人）。三态由调用方通过 modelValue 传入。
const props = defineProps<CheckboxRootProps & { class?: HTMLAttributes['class'] }>()
const delegated = passedProps(props)
</script>

<template>
  <CheckboxRoot
    data-slot="checkbox"
    v-bind="delegated"
    :class="
      cn(
        'peer size-4 shrink-0 rounded-[4px] border border-input bg-background transition-colors duration-150 outline-none',
        'data-[state=checked]:border-primary data-[state=checked]:bg-primary data-[state=checked]:text-primary-foreground',
        'disabled:cursor-not-allowed disabled:opacity-50',
        props.class,
      )
    "
  >
    <CheckboxIndicator class="flex items-center justify-center text-current">
      <Check :size="12" :stroke-width="2.5" />
    </CheckboxIndicator>
  </CheckboxRoot>
</template>
