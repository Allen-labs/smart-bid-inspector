/**
 * 知识库页的真实数据源（替换原来的夹具）。
 *
 * 数据来自三个真实接口：
 * - 手法：由 GET /api/rules 的 53 条规则按类别聚合而来——每一类是一组“怎么看这种手法”，
 *   依据、判定信号、依赖的数据都取规则包里的原文，不另写一份。
 * - 法规 / 案例 / 术语：GET /api/knowledge/items?collection=regulation|case|term
 * - 分类计数：GET /api/knowledge/collections
 *
 * 库里没有内容的集合（案例等）如实返回空，由页面显示空态，不摆假条目。
 */
import { api } from '@/lib/api'
import type { CaseEntry, KnowledgeBase, Regulation, Technique, Term } from '@/lib/types/knowledge-base'

type CategoryKeyAlias = 'B1' | 'B2' | 'B3' | 'B4' | 'B10' | 'B6' | 'B5' | 'B7' | 'B8'

interface RawRule {
  code: string
  stage: 'pre' | 'mid'
  category: string
  category_name: string
  name: string
  grade: string
  basis: string
  patterns: string[]
  statutory: boolean
  needs: string | null
  note: string | null
}

interface RawKnowledgeItem {
  id: string
  title: string
  source: string | null
  source_url: string | null
  legal_level: string | null
  effective_from: string | null
  effective_to: string | null
  status: string
}

/** 招标侧的类别不在这九类里；手法目录只收投标文件分析（标中）的九类 */
const CATEGORY_ORDER: CategoryKeyAlias[] = ['B1', 'B2', 'B3', 'B4', 'B10', 'B6', 'B5', 'B7', 'B8']

const CATEGORY_SUMMARY: Record<string, string> = {
  B1: '不同投标人的电子投标文件出自同一个人、同一台电脑或同一套制作环境。',
  B2: '不同投标人的项目成员或联系方式出现重合，说明背后可能是同一拨人在办。',
  B3: '自主编写的章节文字、图片或报价出现高度相似、规律性差异。',
  B4: '一家投标人的文件里出现另一家的名称、签章或材料。',
  B10: '不同投标人的投标保证金从同一个账户转出。',
  B6: '不同投标人的股东、高管或联系方式存在交叉。',
  B5: '评标专家打分显著偏离，或打分表合计与分项之和不一致。',
  B7: '存在事先约定中标对象的记录，且与报价或响应行为对应。',
  B8: '同一投标人组合跨项目反复出现，并伴随异常报价或无效响应。',
}

/** 一类规则聚成一条“手法”：名称取类别名，信号取各条规则的判定信号 */
function techniqueOf(category: CategoryKeyAlias, rules: RawRule[]): Technique {
  const related = rules.filter((rule) => rule.category === category && rule.stage === 'mid')
  const categoryName = related[0]?.category_name ?? category
  const signals = related.map((rule) =>
    rule.patterns.length && rule.patterns[0] && !rule.patterns[0].startsWith('^')
      ? rule.patterns[0]
      : rule.name,
  )
  const needs = [...new Set(related.map((rule) => (rule.needs || '').trim()).filter(Boolean))]
  const exclusions = related.map((rule) => (rule.note || '').trim()).filter(Boolean)
  return {
    id: category,
    name: categoryName,
    aliases: related.filter((rule) => rule.statutory).map((rule) => rule.name),
    summary: CATEGORY_SUMMARY[category] ?? categoryName,
    categories: [category],
    rules: related.map((rule) => rule.code),
    signals,
    needs: needs.map((item) => ({ label: item, detail: '' })),
    exclusions,
    regulations: related
      .map((rule) => rule.basis)
      .filter(Boolean)
      .slice(0, 1)
      .map((basis) => ({ id: basis, note: '' })),
    cases: [],
    next_steps: related.filter((rule) => rule.note).map((rule) => rule.note!),
  }
}

function regulationOf(item: RawKnowledgeItem): Regulation {
  return {
    id: item.id,
    title: item.title,
    article: item.legal_level || '法规',
    points: [item.source || '来源见条目详情'].filter(Boolean),
    applies_to: 'both',
    summary:
      item.status === 'deprecated'
        ? '这部规定的生效期已结束，只用于说明当时的做法，不作为现行依据。'
        : '现行有效的法规原文，检索与判断依据以它为准。',
    source_url: item.source_url,
    effective_from: item.effective_from,
  }
}

export const knowledgeLive = {
  async getBase(): Promise<KnowledgeBase> {
    const [rules, regulations, cases, terms] = await Promise.all([
      api<{ items: RawRule[] }>('/rules'),
      api<{ items: RawKnowledgeItem[] }>('/knowledge/items?collection=regulation&status=published&page_size=100'),
      api<{ items: RawKnowledgeItem[] }>('/knowledge/items?collection=case&page_size=100'),
      api<{ items: RawKnowledgeItem[] }>('/knowledge/items?collection=term&page_size=100'),
    ])
    const techniques = CATEGORY_ORDER.map((category) => techniqueOf(category, rules.items)).filter(
      (technique) => technique.rules.length > 0,
    )
    return {
      techniques,
      regulations: regulations.items.map(regulationOf),
      cases: cases.items.map(
        (item): CaseEntry => ({
          id: item.id,
          title: item.title,
          year: item.effective_from ? Number(item.effective_from.slice(0, 4)) : 0,
          industry: '',
          story: [item.source || ''],
          found_by: '',
          outcome: '',
          techniques: [],
        }),
      ),
      terms: terms.items.map(
        (item): Term => ({
          id: item.id,
          name: item.title,
          definition: item.source || '',
          related: [],
        }),
      ),
    }
  },
}
