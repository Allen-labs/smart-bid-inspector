/**
 * 登录页示波屏上的关系网络。两幕轮播：
 *   第一幕：一个重点核查的项目——A 与 B 由同一把加密锁、同一账户制作，C 与 D 方案大段雷同，E 没有关联；
 *   第二幕：一个干净项目——同样的五家投标人，九类已查，未见异常。
 * 节点一律匿名（投标人 A 到 E），不出现任何公司名、人名与项目名。
 * 连线是带弧度的信号线：线上挂关系说明与证据编号，形态与颜色区分风险等级。
 */
import type { RiskGrade } from '@/lib/types/analysis'

export type ScopeTone = 'high' | 'suspect' | 'ok'

export interface ScopeNode {
  id: string
  label: string
  x: number
  y: number
  tone: ScopeTone
  meta: string
  index: string
}

export interface ScopeEdge {
  id: string
  from: string
  to: string
  /** 这条关系是什么 */
  label: string
  /** 证据编号 */
  evidence: string
  tone: ScopeTone
  /** 弧线的弓高：负数向一侧弯 */
  bow: number
}

export interface ScopeScenario {
  key: 'grouped' | 'clean'
  status: string
  statusTone: ScopeTone
  nodes: ScopeNode[]
  edges: ScopeEdge[]
  /** 干净那一幕的结论徽标 */
  verdict?: string
  /** 干净那一幕的补充说明 */
  note?: string
}

const GROUPED_NODES: ScopeNode[] = [
  { id: 'a', label: '投标企业 A', x: 108, y: 96, tone: 'high', meta: '11 条线索', index: 'A' },
  { id: 'b', label: '投标企业 B', x: 432, y: 96, tone: 'high', meta: '同一组', index: 'B' },
  { id: 'c', label: '投标企业 C', x: 148, y: 262, tone: 'suspect', meta: '3 条线索', index: 'C' },
  { id: 'd', label: '投标企业 D', x: 472, y: 262, tone: 'suspect', meta: '同一组', index: 'D' },
  { id: 'e', label: '投标企业 E', x: 580, y: 180, tone: 'ok', meta: '无关联', index: 'E' },
]

const CLEAN_NODES: ScopeNode[] = GROUPED_NODES.map((node) => ({ ...node, tone: 'ok', meta: '九类已查' }))

export const SCOPE_SCENARIOS: readonly ScopeScenario[] = [
  {
    key: 'grouped',
    status: '重点核查 · 2 个关联组',
    statusTone: 'high',
    nodes: GROUPED_NODES,
    edges: [
      { id: 'ab', from: 'a', to: 'b', label: '同一把加密锁 · 同一账户 · 4 分钟内制作', evidence: 'E-01 – E-11', tone: 'high', bow: -20 },
      { id: 'cd', from: 'c', to: 'd', label: '12 段文字雷同', evidence: 'E-12 – E-14', tone: 'suspect', bow: -20 },
    ],
  },
  {
    key: 'clean',
    status: '未发现异常 · 没有关联组',
    statusTone: 'ok',
    nodes: CLEAN_NODES,
    edges: [],
    verdict: '九类已查，未见异常',
    note: '五家投标人各自独立投标，项目照常签发',
  },
]

export const toneVar = (tone: ScopeTone): string => `var(--scope-${tone})`

export const gradeOfTone = (tone: ScopeTone): RiskGrade =>
  tone === 'high' ? '重点核查' : tone === 'suspect' ? '疑似异常' : '未发现异常'
