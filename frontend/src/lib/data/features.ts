/**
 * 运行环境开关：由后端决定（GET /api/features），前端只读。
 *
 * 为什么要它：内置项目是本地调试用的夹具，生产库是空的。若把夹具合并进来，
 * 线上会显示并不存在的项目——界面在说谎。
 *
 * 默认关闭：只有后端明确回 { fixtures: true } 才启用。
 * 接口不可用、超时或返回异常一律视为关闭：宁可少显示，不可伪造数据。
 */
let cached: Promise<boolean> | null = null

export function fixturesEnabled(): Promise<boolean> {
  cached ??= fetch('/api/features', { credentials: 'same-origin' })
    .then((response) => (response.ok ? response.json() : { fixtures: false }))
    .then((data: { fixtures?: boolean }) => data.fixtures === true)
    .catch(() => false)
  return cached
}

/** 只给测试与登录切换用：清掉缓存重新取 */
export function resetFixturesFlag(): void {
  cached = null
}
