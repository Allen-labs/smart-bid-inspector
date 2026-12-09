/**
 * 界面上的账号显示名。
 *
 * 管理员是系统身份，界面与报告里统一显示为“系统管理员”，不把个人姓名带出去。
 * 其他账号优先用显示姓名，其次用登录名，避免出现空白。
 */
export function displayNameOf(user: {
  display_name?: string | null
  username?: string | null
  role?: string | null
  role_name?: string | null
}): string {
  if (user.role === 'admin' || user.role_name === '系统管理员') return '系统管理员'
  const name = (user.display_name ?? '').trim()
  if (name) return name
  const username = (user.username ?? '').trim()
  return username || '未命名账号'
}
