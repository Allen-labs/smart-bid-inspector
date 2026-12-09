/**
 * 运行环境开关：由后端决定（GET /api/features），前端只读。
 *
 * 为什么要它：内置项目与内置总览是本地演示用的夹具，生产库是空的，
 * 若照旧合并进来，线上会显示 6 个并不存在的项目——界面在说谎。
 * 所以生产（INSPECTOR_FIXTURES_ENABLED=false）只显示真实数据。
 */
let cached: Promise<boolean> | null = null

export function fixturesEnabled(): Promise<boolean> {
  cached ??= fetch('/api/features', { credentials: 'same-origin' })
    .then((response) => (response.ok ? response.json() : { fixtures: true }))
    .then((data: { fixtures?: boolean }) => data.fixtures !== false)
    .catch(() => true)
  return cached
}

/** 只给测试与登录切换用：清掉缓存重新取 */
export function resetFixturesFlag(): void {
  cached = null
}
