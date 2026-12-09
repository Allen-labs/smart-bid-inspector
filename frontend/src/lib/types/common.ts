/** 通用类型：分页、健康检查。其余类型按领域放在同目录的各个文件里，由 index.ts 汇总导出。 */

export interface Page<T> {
  items: T[]
  total: number
}

export type HealthStatus = 'ok' | 'degraded' | 'down'

export interface HealthCheck {
  status: HealthStatus
  detail: string
  latency_ms?: number
  free_gb?: number
}

export interface Health {
  status: HealthStatus
  checks: Record<string, HealthCheck>
}
