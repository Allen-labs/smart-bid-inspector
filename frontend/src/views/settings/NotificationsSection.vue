<script setup lang="ts">
/**
 * 通知：四种渠道（站内、群机器人、Webhook、邮件）。
 * 渠道的启停与配置都来自真实接口，配好可以发一条测试；通知正文只带对象名称与链接，不带材料原文。
 */
import Panel from '@/components/common/Panel.vue'
import NotificationChannels from '@/components/settings/NotificationChannels.vue'
</script>

<template>
  <div class="space-y-5">
    <Panel title="通知渠道" description="站内通知始终开启；飞书、企业微信、钉钉群机器人、Webhook 与邮件按需接入，配好可以发一条测试">
      <NotificationChannels />
    </Panel>

    <p class="text-xs leading-[1.7] text-muted-foreground">
      通知正文只带对象名称与链接，不带材料原文；联网策略为“离线”时只发站内通知，不外发。
    </p>
  </div>
</template>
