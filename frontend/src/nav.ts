/**
 * 主导航。八项分三组，用细分隔线隔开，不加组名：
 *   看和办      总览   项目
 *   依据        知识库   规则库
 *   能力与系统  智能体   模型服务   检索平台   配置
 * 每一项对应一类用户要办的事。侧栏只放导航，不堆项目，不放系统状态。
 * permission 表示看到这一项需要的权限点；不写表示登录即可见。
 */
import type { FunctionalComponent } from 'vue'
import { BookOpen, Bot, Cpu, FolderKanban, Radar, Search, Settings, SlidersHorizontal } from '@lucide/vue'

export interface NavItem {
  label: string
  to: string
  icon: FunctionalComponent
  /** 有其中任一个权限点才显示 */
  permissions?: string[]
}

export interface NavGroup {
  items: NavItem[]
}

export const NAV_GROUPS: NavGroup[] = [
  {
    items: [
      { label: '总览', to: '/', icon: Radar },
      { label: '项目', to: '/projects', icon: FolderKanban },
    ],
  },
  {
    items: [
      { label: '知识库', to: '/knowledge', icon: BookOpen },
      { label: '规则库', to: '/rules', icon: SlidersHorizontal },
    ],
  },
  {
    items: [
      { label: '智能体', to: '/agent', icon: Bot },
      { label: '模型服务', to: '/models', icon: Cpu },
      { label: '检索平台', to: '/retrieval', icon: Search },
      { label: '配置', to: '/settings', icon: Settings, permissions: ['user.manage', 'audit.view', 'notification.configure'] },
    ],
  },
]

/** 项目内的三个页签，与主线三步一一对应 */
export const PROJECT_TABS = [
  { key: 'materials', label: '材料', hint: '招标文件、各家投标文件、平台导出表' },
  { key: 'analysis', label: '分析', hint: '线索、关联组、推理过程' },
  { key: 'report', label: '报告', hint: '风险分析报告与导出' },
  { key: 'entities', label: '实体关系', hint: '公司、人员、账户之间的关联图' },
  { key: 'settings', label: '项目设置', hint: '本次分析的开关、成员与项目信息' },
] as const

export type ProjectTab = (typeof PROJECT_TABS)[number]['key']
