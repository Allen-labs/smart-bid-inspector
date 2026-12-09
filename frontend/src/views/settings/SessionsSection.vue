<script setup lang="ts">
/** 会话管理：谁在线、从哪登的、可以结束哪个会话。 */
import Panel from '@/components/common/Panel.vue'
import SessionManager from '@/components/settings/SessionManager.vue'
</script>

<template>
  <Panel title="会话管理" description="每个人的登录会话；换设备、换浏览器各算一个，发现陌生设备可以立即结束">
    <SessionManager />
  </Panel>
</template>
