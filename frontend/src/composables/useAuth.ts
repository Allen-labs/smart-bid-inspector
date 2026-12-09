/**
 * 登录状态。全站共用一份：state 来自 /auth/state，登录、退出后刷新。
 * 权限点用 has('finding.review') 判断；路由与导航里写 meta.permission / nav 的 permission。
 */
import { computed, ref } from 'vue'

import { ApiError, api } from '@/lib/api'

export interface AuthUser {
  id: string
  username: string
  display_name: string
  role: string
  role_name?: string
  permissions: string[]
  /** 只能看脱敏数据（领导、访客） */
  masked?: boolean
}

export interface DemoAccount {
  username: string
  display_name: string
  role: string
}

export interface AuthState {
  /** 是否已初始化管理员；false 时进入“设置管理员或载入示例” */
  initialized: boolean
  user: AuthUser | null
  demo_accounts: DemoAccount[]
}

const state = ref<AuthState>({ initialized: true, user: null, demo_accounts: [] })
/** 后端是否带登录体系。旧版本后端没有 /auth/state，这时不拦人去登录，页面照常可用。 */
const available = ref(false)
const loading = ref(false)
const loaded = ref(false)
let pending: Promise<void> | null = null

async function refresh(): Promise<void> {
  try {
    state.value = await api<AuthState>('/auth/state')
    available.value = true
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) available.value = false
    // 后端还没起来：按未登录处理，页面会显示正在启动
    state.value = { ...state.value, user: null }
  } finally {
    loaded.value = true
    pending = null
  }
}

/** 首次调用时取一次状态，之后用缓存；force 为真时重新取。 */
function load(force = false): Promise<void> {
  if (force || !loaded.value) {
    pending ??= refresh()
    return pending
  }
  return Promise.resolve()
}

async function login(username: string, password: string): Promise<void> {
  loading.value = true
  try {
    await api('/auth/login', { method: 'POST', json: { username, password } })
    await refresh()
  } finally {
    loading.value = false
  }
}

async function logout(): Promise<void> {
  try {
    await api('/auth/logout', { method: 'POST' })
  } finally {
    state.value = { ...state.value, user: null }
  }
}

async function setup(input: { username: string; display_name: string; password: string }): Promise<void> {
  loading.value = true
  try {
    await api('/auth/setup', { method: 'POST', json: input })
    await refresh()
  } finally {
    loading.value = false
  }
}

export function useAuth() {
  const user = computed(() => state.value.user)
  const permissions = computed(() => new Set(state.value.user?.permissions ?? []))
  // 后端还没有登录体系时不做权限过滤，页面照常可用；登录体系上线后按权限点判断
  const has = (perm?: string) => !perm || !available.value || permissions.value.has(perm)
  return {
    state,
    available,
    user,
    permissions,
    has,
    loading,
    load,
    login,
    logout,
    setup,
    /** 进入需要权限的页面前调用；未登录时由路由守卫处理 */
    ensure: () => load(),
  }
}
