<script setup lang="ts">
import { Compass } from '@lucide/vue'

import EmptyState from '@/components/common/EmptyState.vue'
import { Button } from '@/components/ui/button'
import AppShell from '@/layouts/AppShell.vue'
</script>

<template>
  <AppShell>
    <div class="py-10">
      <EmptyState :icon="Compass" title="页面不存在" description="地址可能有误，或者这个页面在当前版本中没有开放。">
        <Button as-child>
          <RouterLink to="/">回到总览</RouterLink>
        </Button>
      </EmptyState>
    </div>
  </AppShell>
</template>
