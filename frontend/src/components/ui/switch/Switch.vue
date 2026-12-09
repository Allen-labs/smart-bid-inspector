<script setup lang="ts">
import { SwitchRoot, SwitchThumb } from 'reka-ui'
import type { HTMLAttributes } from 'vue'
import { computed } from 'vue'

import { cn } from 'cn'

// 开关：设置项的即时生效。标签文字由调用方放在旁边，这里只有控件。
//
// 注意：这里必须显式声明 modelValue / disabled 等 props。
// 之前写成 `defineProps<SwitchRootProps & {...}>()` 只引用了类型，Vue 在运行时
// 解析不出导入接口里的字段，modelValue 会退化成普通属性，reka-ui 永远收到 undefined，
// 于是所有开关都渲染成“关闭”——即使它旁边的文字写着“已启用”。
// 这类“显示与真实状态不一致”的缺陷会直接误导操作。
const props = withDefaults(
  defineProps<{
    modelValue?: boolean | null
    disabled?: boolean
    id?: string
    name?: string
    value?: string
    class?: HTMLAttributes['class']
  }>(),
  { modelValue: false, disabled: false, id: undefined, name: undefined, value: undefined, class: undefined },
)

const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()

const checked = computed(() => props.modelValue === true)
</script>

<template>
  <SwitchRoot
    :id="props.id"
    :name="props.name"
    :value="props.value"
    :model-value="checked"
    :disabled="props.disabled"
    data-slot="switch"
    :class="
      cn(
        'peer inline-flex h-5 w-9 shrink-0 items-center rounded-full border border-transparent transition-colors duration-150 outline-none',
        'data-[state=checked]:bg-primary data-[state=unchecked]:bg-input',
        'disabled:cursor-not-allowed disabled:opacity-50',
        props.class,
      )
    "
    @update:model-value="(value: boolean) => emit('update:modelValue', value)"
  >
    <SwitchThumb
      class="pointer-events-none block size-4 rounded-full bg-background shadow-card transition-transform duration-150 data-[state=checked]:translate-x-4 data-[state=unchecked]:translate-x-0.5"
    />
  </SwitchRoot>
</template>
