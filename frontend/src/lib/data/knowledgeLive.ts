/**
 * 知识库页的真实数据源（替换原来的夹具）。
 *
 * 数据来自三个真实接口：
 * - 手法：由 GET /api/rules 的 55 条规则按类别聚合而来——每一类是一组“怎么看这种手法”，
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

/**
 * 每一类手法固定的三块说明：需要什么数据、什么情况不算、发现后核实什么。
 * 规则包里写清了的，用规则包原文；没写的，用这里按核查口径补齐，不留空白卡片。
 */
const CATEGORY_DETAIL: Record<string, { needs: string; exclusions: string; steps: string[] }> = {
  B1: {
    needs: '各投标文件的文档属性（作者、最后保存者、公司、创建与修改时间、编辑会话标识），以及平台导出的制作机器码、加密锁号与上传 IP。',
    exclusions: '招标文件模板内容与软件默认用户名不算；同一家投标人的多份文件之间不比对；还需排除同一打印店或平台统一转换。',
    steps: [
      '调取原始电子文件，核对作者、最后保存者与公司属性。',
      '核对创建与修改时间，确认是否在同一时段、同一环境制作。',
      '调取平台制作机器码、加密锁号与上传 IP 记录，与文件属性互相印证。',
    ],
  },
  B2: {
    needs: '各家投标文件正文中的项目成员、联系人、电话、邮箱与证件号，以及授权委托书。',
    exclusions: '仅姓名相同不能推定同一人；须有联系方式或证件号互证，或经身份核验确认。',
    steps: [
      '核对身份证号、社保缴纳单位与任职关系。',
      '调取授权委托书与投标文件签署记录，确认由谁办理投标事宜。',
      '向当事人核实是否为同一人，或存在代办、挂靠情形。',
    ],
  },
  B3: {
    needs: '投标文件自主编写章节的正文与图片指纹，以及开标记录中的各投标人报价。',
    exclusions: '招标文件强制照录的段落、通用产品图与厂商公共素材不算；报价比较须先排除分项口径不一致的情形。',
    steps: [
      '逐段确认相似内容是否照录招标文件或厂商公共说明。',
      '对报价差异，核对分项单价、工程量与成本构成。',
      '调取编制过程文件，确认是否由同一单位或同一人编制。',
    ],
  },
  B4: {
    needs: '各家投标文件全文与投标人名单，用于检索他方公司名称、签章与材料。',
    exclusions: '下载、合并、归档时的错放须先排除；说明业绩、分包等合理引用的情形不算。',
    steps: [
      '回看原始提交件，确认是否为错放或版本混用。',
      '核对两家文件的编制、打印与归档流程。',
      '调取平台上传记录，确认上传主体与时间。',
    ],
  },
  B10: {
    needs: '开标记录中的保证金转出账户，以及银行回单或平台缴纳记录。',
    exclusions: '同一集团统一代缴、招标代理统一收取等存在委托或代收关系的情形，须先核实再判断。',
    steps: [
      '调取保证金转出账户的开户信息与转账凭证。',
      '确认实际付款人与投标人的关系，核对委托代缴材料。',
      '核对转账时间与金额，确认是否由同一主体操作。',
    ],
  },
  B6: {
    needs: '企业登记信息中的股东、高管、注册地址与联系方式（外部企业数据）。',
    exclusions: '主体关联不等于本次投标行为串通；仅同一地址注册、同一代办机构办理的，须结合行为线索判断。',
    steps: [
      '调取工商登记与股权结构，核对股东、实际控制人与高管。',
      '核对人员任职与社保关系，确认是否存在交叉任职。',
      '将主体关联与报价、文件制作等行为线索合并判断。',
    ],
  },
  B5: {
    needs: '评标打分表（各专家对各家投标人的分项评分与汇总）。',
    exclusions: '单次打分偏离不足以认定串通；评分细则允许的自由裁量幅度内不算异常。',
    steps: [
      '调取评分表原件与评分细则，核对分项与合计。',
      '核对专家与投标人之间是否存在利益关系。',
      '比对同一位专家对其他投标人的打分，确认偏离是否系统性。',
    ],
  },
  B7: {
    needs: '评审记录、约谈或沟通记录，以及投标报价与响应文件。',
    exclusions: '未提供约定材料时，不得从中标结果或报价排序反推事先约定。',
    steps: [
      '调取评审记录、约谈或沟通记录，确认约定内容。',
      '核对约定对象与实际报价、响应行为是否对应。',
      '核实参与约定的人员身份及其与投标人的关系。',
    ],
  },
  B8: {
    needs: '跨项目的历史投标记录（投标人组合、报价与响应结果）。',
    exclusions: '共同参投本身不足以认定陪标；须有跨项目重复与异常行为互证。',
    steps: [
      '调取同一组合的跨项目投标记录，统计共同参投次数。',
      '核对各次报价与响应行为，识别固定陪标或轮流中标规律。',
      '结合本项目线索，判断是否属于同一团伙的持续行为。',
    ],
  },
}

/** 一类规则聚成一条“手法”：名称取类别名，信号取各条规则的判定信号 */
function techniqueOf(category: CategoryKeyAlias, rules: RawRule[]): Technique {
  const related = rules.filter((rule) => rule.category === category && rule.stage === 'mid')
  const categoryName = related[0]?.category_name ?? category
  const detail = CATEGORY_DETAIL[category]
  const signals = related.map((rule) =>
    rule.patterns.length && rule.patterns[0] && !rule.patterns[0].startsWith('^')
      ? rule.patterns[0]
      : rule.name,
  )
  // 规则包写了 needs / note 的用原文；没写的用这一类固定的说明补齐，不把空卡片露给用户
  const needs = [...new Set(related.map((rule) => (rule.needs || '').trim()).filter(Boolean))]
  const exclusions = [...new Set(related.map((rule) => (rule.note || '').trim()).filter(Boolean))]
  return {
    id: category,
    name: categoryName,
    aliases: [],
    summary: CATEGORY_SUMMARY[category] ?? categoryName,
    categories: [category],
    rules: related.map((rule) => rule.code),
    signals,
    needs: (needs.length ? needs : detail ? [detail.needs] : []).map((item) => ({ label: item, detail: '' })),
    exclusions: exclusions.length ? exclusions : detail ? [detail.exclusions] : [],
    regulations: related
      .map((rule) => rule.basis)
      .filter(Boolean)
      .slice(0, 1)
      .map((basis) => ({ id: basis, note: '' })),
    cases: [],
    next_steps: detail?.steps ?? [],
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
