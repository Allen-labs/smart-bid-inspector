import { createRouter, createWebHistory } from 'vue-router'

import { UNAUTHORIZED_EVENT } from '@/lib/api'
import { useAuth } from '@/composables/useAuth'
import { PROJECT_TABS } from '@/nav'

// meta.title 按《产品用语表》；meta.note 是页头的一句话说明；meta.public 表示不需要登录。
// 项目里的页签写在路径里，分享出去也能回到同一处；列表筛选只用 status 一个参数。

const PROJECT_PATH = '/projects/:id'
const projectTab = PROJECT_TABS.map((tab) => tab.key).join('|')

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { title: '登录', public: true },
    },
    {
      path: '/',
      name: 'overview',
      component: () => import('@/views/OverviewView.vue'),
      meta: { title: '总览', note: '围标串标风险的全貌' },
    },
    {
      path: '/projects',
      name: 'projects',
      component: () => import('@/views/ProjectsView.vue'),
      meta: { title: '项目', note: '每一次招标的全部分析' },
    },
    {
      path: '/projects/new',
      name: 'new-project',
      component: () => import('@/views/NewProjectView.vue'),
      meta: { title: '新建项目', note: '填项目信息，上传材料', backTo: '/projects' },
    },
    {
      path: `${PROJECT_PATH}`,
      redirect: (to) => `/projects/${String(to.params.id ?? '')}/analysis`,
    },
    {
      path: `${PROJECT_PATH}/:tab(${projectTab})`,
      name: 'project',
      component: () => import('@/views/project/ProjectWorkspace.vue'),
      meta: { title: '项目' },
    },
    {
      path: '/knowledge',
      name: 'knowledge',
      component: () => import('@/views/KnowledgeView.vue'),
      meta: { title: '知识库', note: '围标串标怎么判、依据是什么' },
    },
    {
      path: '/rules',
      name: 'rules',
      component: () => import('@/views/RulesView.vue'),
      meta: { title: '规则库', note: '系统按什么规则找线索' },
    },
    {
      path: '/agent',
      name: 'agent',
      component: () => import('@/views/AgentView.vue'),
      meta: { title: '智能体', note: '模型与规则怎么配合' },
    },
    {
      path: '/models',
      name: 'models',
      component: () => import('@/views/ModelSettingsView.vue'),
      meta: { title: '模型服务', note: '分析与智能体共用的模型底座' },
    },
    {
      path: '/retrieval',
      name: 'retrieval',
      component: () => import('@/views/RetrievalView.vue'),
      meta: { title: '检索平台', note: '接入检索源来补证' },
    },
    {
      path: '/settings',
      redirect: '/settings/groups',
    },
    {
      path: '/settings/:section(groups|notifications|sessions|audit|system)',
      name: 'settings',
      component: () => import('@/views/settings/SettingsView.vue'),
      meta: { title: '配置', note: '人员、通知、审计与系统' },
    },

    /* 旧地址自动跳转到新的位置 */
    { path: '/runs-page', redirect: '/' },
    { path: '/new', redirect: '/projects/new' },
    { path: '/external', redirect: '/retrieval' },
    { path: '/external/board', redirect: '/' },
    { path: '/sources', redirect: '/retrieval' },
    { path: '/compare', redirect: '/' },
    { path: '/system', redirect: '/settings/system' },
    { path: '/admin/users', redirect: '/settings/groups' },
    { path: '/admin/roles', redirect: '/settings/groups' },
    { path: '/admin/audit', redirect: '/settings/audit' },
    { path: '/admin/notifications', redirect: '/settings/notifications' },
    { path: '/admin/system', redirect: '/settings/system' },

    {
      path: '/:pathMatch(.*)*',
      name: 'not-found',
      component: () => import('@/views/NotFoundView.vue'),
      meta: { title: '页面不存在', public: true },
    },
  ],
  scrollBehavior: () => ({ top: 0 }),
})

// 标签页标题跟着页面走，多开标签时能分清
router.afterEach((to) => {
  document.title = `${String(to.meta.title ?? '慧眼识标')} · 慧眼识标`
})

// 登录守卫：除公开页面外都要登录。
router.beforeEach(async (to) => {
  const auth = useAuth()
  await auth.load()
  if (!auth.available.value) return true
  if (to.meta.public) {
    // 已登录的人再打开登录页，直接回总览
    if (to.name === 'login' && auth.user.value) return { path: '/' }
    return true
  }
  if (!auth.user.value) return { path: '/login', query: { redirect: to.fullPath } }
  return true
})

// 会话失效（接口返回 401）：带着当前地址去登录页，登录后回到原处
window.addEventListener(UNAUTHORIZED_EVENT, () => {
  const current = router.currentRoute.value
  if (current.name !== 'login') {
    void router.push({ path: '/login', query: { redirect: current.fullPath } })
  }
})
