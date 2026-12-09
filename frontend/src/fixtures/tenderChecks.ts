/**
 * 招标文件体检的假数据。结论等级用体检自己的尺子（重点关注 / 疑似风险 / 未发现异常），
 * 依据原文抄自规则包 packs/lighting-maintenance/rules/pre_tender.yaml 各规则的 basis 字段。
 */
import { tz } from './catalog'
import type { TenderCheckResult } from '@/lib/types/analysis'

export const TENDER_CHECKS: Record<string, TenderCheckResult> = {
  /** 项目一：2026年度园区路灯及景观照明养护工程 */
  a41c0f7e9b21: {
    status: 'done',
    checked_at: tz('2026-11-18T09:26:40'),
    requirement_count: 64,
    issues: [
      {
        id: 'A3-04',
        category: 'A3',
        title: '业绩金额或数量门槛与项目规模不相称',
        grade: '重点关注',
        quote: '投标人须具有单项合同金额 1500 万元以上的道路照明养护业绩不少于 3 个',
        page_no: 12,
        suggestion: '本项目最高限价 920 万元，业绩门槛定为 1500 万元偏高。建议调整为不低于本项目限价的 70%，数量减为 1 个。',
        basis: '《政府采购需求管理办法》（财库〔2021〕22 号）第十八条、《政府采购货物和服务招标投标管理办法》（财政部令第 87 号）第十七条',
      },
      {
        id: 'A6-04',
        category: 'A6',
        title: '主观分区间过宽或无量化标准',
        grade: '疑似风险',
        quote: '养护实施方案的针对性、科学性、可行性：优得 10—14 分，良得 6—9 分，一般得 1—5 分',
        page_no: 21,
        suggestion: '把每一档写成可核对的条目，并写明各档对应的分值。',
        basis: '《政府采购货物和服务招标投标管理办法》（财政部令第 87 号）第五十五条',
      },
    ],
  },

  /** 项目二：员工办公笔记本电脑及台式机采购项目 */
  b7e2d4a09c15: {
    status: 'done',
    checked_at: tz('2026-11-14T10:41:15'),
    requirement_count: 38,
    issues: [
      {
        id: 'A5-01',
        category: 'A5',
        title: '直接指定品牌、型号、原产地或中标人',
        grade: '重点关注',
        quote: '所投台式计算机、笔记本电脑须为附件三《产品选型表》列明的品牌与型号，其他品牌不得参与投标',
        page_no: 17,
        suggestion: '改为按配置要求编写技术参数（处理器、内存、存储、屏幕等），不指定品牌与型号；确需列明参考品牌的，注明“或相当于”并给出不少于 3 个品牌。',
        basis: '《中华人民共和国政府采购法实施条例》第二十条第（六）项、《中华人民共和国招标投标法实施条例》第三十二条第（五）项',
      },
    ],
  },

  /** 项目三：集团总部大楼物业服务采购项目 */
  c91a6f3e7d02: {
    status: 'done',
    checked_at: tz('2026-11-20T14:08:53'),
    requirement_count: 41,
    issues: [],
  },

  /** 项目四：培训中心教学楼修缮工程 */
  d40b8e2fa6c15: {
    status: 'done',
    checked_at: tz('2026-11-06T15:22:18'),
    requirement_count: 57,
    issues: [
      {
        id: 'A7-07',
        category: 'A7',
        title: '超长质保或过高响应要求',
        grade: '疑似风险',
        quote: '修缮部位自竣工验收合格之日起保修期不低于 8 年；保修期内接到报修后，维修人员须在 2 小时内到达现场',
        page_no: 24,
        suggestion: '8 年保修超出修缮工程的通常约定。建议按《建设工程质量管理条例》对各部位的最低保修期限分别约定，响应时限结合校区作息确定并写明超时的费用承担方式。',
        basis: '《中华人民共和国政府采购法实施条例》第二十条第（二）项',
      },
    ],
  },

  /** 项目五：滨江景观照明设施运行维护服务项目 */
  e5f7a1b9d038: {
    status: 'never',
    checked_at: null,
    requirement_count: 0,
    issues: [],
  },

  /** 项目六：数据园区安保服务采购项目 */
  f28c6d4b0e71: {
    status: 'never',
    checked_at: null,
    requirement_count: 0,
    issues: [],
  },
}
