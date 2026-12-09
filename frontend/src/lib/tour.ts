/**
 * 三步引导的状态与路线。引导是"真的"：每一步都把用户带到真实页面、
 * 高亮真实控件，用户可以就地操作，也可以上一步/下一步/跳过。
 */
import { reactive } from 'vue'

export interface TourStep {
  /** 这一步落到哪个页面 */
  route: string
  title: string
  body: string
  /** 要高亮的真实控件（CSS 选择器；找不到就只出提示卡） */
  selector?: string
}

export const tour = reactive({
  /** -1 关闭；0..n 当前步 */
  step: -1,
  /** 第 3 步要用一个真实项目；开始引导时解析 */
  projectId: '',
})

export const TOUR_STEPS: TourStep[] = [
  {
    route: '/new',
    title: '第 1 步 · 建项目，传材料',
    body: '项目名称填好后，把招标文件和各家投标文件拖进各自的文件区；整个文件夹拖进来，子文件夹名会当作投标人名。',
    selector: '#project-name',
  },
  {
    route: '/projects',
    title: '第 2 步 · 项目与风险等级',
    body: '所有项目都在这里。每次分析完成后，风险等级、材料数、投标人数一目了然；点项目名进入分析。',
    selector: 'table',
  },
  {
    route: '__PROJECT_FINDINGS__',
    title: '第 3 步 · 复核线索，导出风险分析报告',
    body: '逐条看线索的证据与原文，在关联组详情里确认、排除或记为待核。复核完成后，在「报告」页签导出一份风险分析报告。',
    selector: undefined,
  },
]

export function tourStart(projectId: string) {
  tour.projectId = projectId
  tour.step = 0
}

export function tourStepRoute(step: number): string {
  const def = TOUR_STEPS[step]
  if (!def) return '/'
  return def.route.replace('__PROJECT_FINDINGS__', tour.projectId ? `/projects/${tour.projectId}?tab=findings` : '/projects')
}

export function tourNext() {
  if (tour.step < TOUR_STEPS.length - 1) tour.step += 1
  else tourClose()
}

export function tourPrev() {
  if (tour.step > 0) tour.step -= 1
  else tourClose()
}

export function tourClose() {
  tour.step = -1
}
