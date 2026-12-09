<script setup lang="ts">
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import { computed, ref, watch } from 'vue'
import { toast } from 'vue-sonner'

import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { errorText } from '@/lib/api'
import { biddersApi } from '@/lib/api/project'
import type { Bidder } from '@/lib/types'

// 新增或编辑投标人。传了 bidder 就是编辑
const open = defineModel<boolean>('open', { default: false })
const props = defineProps<{ projectId: string; bidder?: Bidder | null }>()

const empty = () => ({ name: '', credit_code: '', package_no: '', note: '' })
const form = ref(empty())
const serverError = ref('')

watch(open, (value) => {
  if (value) {
    form.value = props.bidder
      ? { name: props.bidder.name, credit_code: props.bidder.credit_code ?? '', package_no: props.bidder.package_no ?? '', note: props.bidder.note ?? '' }
      : empty()
    serverError.value = ''
  }
})

const creditCodeInvalid = computed(() => form.value.credit_code.trim().length > 0 && form.value.credit_code.trim().length !== 18)

const queryClient = useQueryClient()
const { mutate: submit, isPending: saving } = useMutation({
  mutationFn: () => {
    const body = {
      name: form.value.name.trim(),
      credit_code: form.value.credit_code.trim() || null,
      package_no: form.value.package_no.trim() || null,
      note: form.value.note.trim() || null,
    }
    return props.bidder ? biddersApi.update(props.bidder.id, body) : biddersApi.create(props.projectId, body)
  },
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: ['project', props.projectId] })
    toast.success(props.bidder ? '投标人档案已保存' : `已新增投标人「${form.value.name.trim()}」，可以上传它的投标文件了`)
    open.value = false
  },
  onError: (error) => {
    serverError.value = errorText(error)
  },
})
</script>

<template>
  <Dialog v-model:open="open">
    <DialogContent class="sm:max-w-[480px]">
      <DialogHeader>
        <DialogTitle>{{ bidder ? '编辑投标人' : '新增投标人' }}</DialogTitle>
        <DialogDescription>投标文件必须挂在某一家投标人名下。先把投标人建好，再上传它的文件。</DialogDescription>
      </DialogHeader>

      <form class="space-y-4" novalidate @submit.prevent="submit()">
        <div class="space-y-2">
          <Label for="bidder-name">投标人名称 <span class="text-destructive">*</span></Label>
          <Input id="bidder-name" v-model="form.name" maxlength="200" placeholder="与投标文件封面一致的公司全称" autocomplete="off" />
        </div>
        <div class="grid gap-4 sm:grid-cols-2">
          <div class="space-y-2">
            <Label for="bidder-credit">统一社会信用代码</Label>
            <Input id="bidder-credit" v-model="form.credit_code" maxlength="18" placeholder="选填，18 位" class="tabular-nums" autocomplete="off" />
            <p v-if="creditCodeInvalid" class="text-xs text-destructive">信用代码应为 18 位，现在 {{ form.credit_code.trim().length }} 位</p>
          </div>
          <div class="space-y-2">
            <Label for="bidder-package">标段 / 包号</Label>
            <Input id="bidder-package" v-model="form.package_no" maxlength="50" placeholder="选填" autocomplete="off" />
          </div>
        </div>
        <div class="space-y-2">
          <Label for="bidder-note">备注</Label>
          <Textarea id="bidder-note" v-model="form.note" maxlength="2000" rows="3" placeholder="选填：例如联合体成员、代理机构等" />
        </div>
        <p v-if="serverError" class="text-sm text-destructive">{{ serverError }}</p>

        <DialogFooter>
          <Button type="button" variant="outline" @click="open = false">取消</Button>
          <Button type="submit" :disabled="!form.name.trim() || creditCodeInvalid || saving">
            {{ saving ? '保存中…' : '保存' }}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
</template>
