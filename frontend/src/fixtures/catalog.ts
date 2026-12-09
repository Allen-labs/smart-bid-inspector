/**
 * 各个项目共用的目录：经办人与复核人的显示名（虚构姓名的账号）、分组、待补数据的说法。
 * 日期都落在 2026 年 11 月到 12 月。
 */

export const PEOPLE = {
  operator: ['竺文岚'],
  reviewer: ['池叙白'],
  leader: '屈望舒',
}

export const GROUPS = ['园区设施管理组', '采购一组', '采购二组', '后勤保障组']

/** 复核留痕里的经办人与复核人：直接写显示名 */
export const ACTOR = { operator: '竺文岚', reviewer: '池叙白' }

export const tz = (local: string): string => `${local}+08:00`

/**
 * 待补数据的目录。to 里的 :id 在取数时换成项目编号。
 */
export interface MissingSpec {
  key: string
  label: string
  categories: Array<'B1' | 'B2' | 'B3' | 'B4' | 'B10' | 'B6' | 'B5' | 'B7' | 'B8'>
  unlocks: string
  how: string
  action: { label: string; to: string }
}

export const MISSING: Record<string, MissingSpec> = {
  registry: {
    key: 'registry',
    label: '企业股东与高管数据',
    categories: ['B6'],
    unlocks: '能分析股东关联',
    how: '在检索平台登记企业登记信息，或上传企业信用信息',
    action: { label: '去检索平台', to: '/retrieval' },
  },
  history: {
    key: 'history',
    label: '历史项目记录',
    categories: ['B7', 'B8'],
    unlocks: '能分析约定特定中标与陪标',
    how: '导入本单位近三年的中标记录',
    action: { label: '查看怎么导入', to: '/retrieval' },
  },
  evaluation: {
    key: 'evaluation',
    label: '评标资料',
    categories: ['B5'],
    unlocks: '能分析评标打分异常',
    how: '上传评分汇总表和各位专家的评分表',
    action: { label: '去上传', to: '/projects/:id/materials' },
  },
  platform: {
    key: 'platform',
    label: '开标记录导出表',
    categories: ['B1'],
    unlocks: '能分析制作机器码、加密锁号与上传地址',
    how: '从交易平台导出开标记录后上传',
    action: { label: '去上传', to: '/projects/:id/materials' },
  },
  bids: {
    key: 'bids',
    label: '其余投标文件',
    categories: ['B1', 'B2', 'B3', 'B4', 'B10'],
    unlocks: '两家以上的投标文件才能互相比对',
    how: '上传其余各家的投标文件',
    action: { label: '去上传', to: '/projects/:id/materials' },
  },
  scan: {
    key: 'scan',
    label: '两份扫描件的文字识别',
    categories: ['B1', 'B2', 'B3', 'B4', 'B10'],
    unlocks: '扫描件认出文字后才能比对',
    how: '重新上传带文字层的版本，或在材料页发起文字识别',
    action: { label: '去处理', to: '/projects/:id/materials' },
  },
}
