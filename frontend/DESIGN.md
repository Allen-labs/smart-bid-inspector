# 设计规范

> 慧眼识标界面的唯一视觉依据。令牌在 `src/tokens.css`，基础组件在 `src/components/ui`，图形组件在 `src/components/viz`。
> 页面只用这里列出的令牌与组件，不写自定义颜色、圆角、阴影、字体。文案按《21-全面整改计划》第 9 章。

## 1. 方向：浅色的精密仪器

机身是浅色的，关系图谱画在一块深色示波屏上。产品的核心是“一眼看出谁和谁有关系”，所以标志性的图形只有一张：示波屏上的关系网络。

- **机身**：浅冷灰的画布，白色面板浮在上面，发丝边，一档阴影。层级靠留白与一像素边框，不靠卡片套卡片。
- **示波屏**：深藏青的屏底加 24 像素的细网格（`.scope`）。关系图谱、带动画的网络只画在这里。信号青只出现在示波屏里。
- **主色藏青**：只表示“可操作、当前选中”，不表示风险。
- **红色只留给“重点核查”**。疑似异常是琥珀，一般关注是青蓝，未发现异常是绿，暂无法评级是灰。
- **精密感从哪来**：等宽数字、发丝刻度、克制的 6 像素控件圆角、示波屏四角的图例、一像素的分割线。
- 动效只用在状态变化与进入：页面 180 毫秒淡入上移、关键数字滚动、条形依次长出、连线依次画出并流动、分析进行时图谱逐步点亮。全部遵循系统的“减少动态效果”。

### 1.1 标志

一只慧眼，瞳孔是一张关系网的中心。两头尖的杏叶眼形，线粗 2；虹膜是一个菱形关系网，四个白色节点连着中间信号青的瞳孔；底板是圆角 8 的藏青方块（`#13265a`）。32 网格上画的，16 像素仍然成立。

- 字标：慧眼识标（16.5 像素，600），下一行“围标串标风险分析”（12 像素，次文字色）。
- 智能体的形象就是这只眼：工作时瞳孔发出扫描波、眼睛眨动（`AgentMark` 的 `thinking`）。
- 不画放大镜、盾牌、印章、吉祥物。

## 2. 颜色

全部是令牌，值在 `tokens.css`。组件里只写类名。

| 用途 | 类名 | 说明 |
|---|---|---|
| 画布 / 面板 | `bg-background` / `bg-card` | `#f3f4f7` / `#ffffff` |
| 正文 / 次文字 / 第三层 | `text-foreground` / `text-muted-foreground` / `text-foreground-3` | 对比度分别约 15:1、6:1、4.9:1 |
| 发丝边 / 输入边 | `border-border` / `border-line-strong` / `border-input` | |
| 主色 | `bg-primary` `text-primary` `bg-primary-soft` | 按钮、链接、选中态 |
| 浅灰填充 | `bg-muted` `bg-secondary` `bg-accent` | 表头、悬停行、次要区块 |
| 危险 | `text-destructive` | 删除、报错 |
| 示波屏 | `.scope`，`text-ink-text` `text-ink-text-dim` `bg-ink-2` `border-ink-border` | 屏上文字与分隔 |
| 信号青 | `text-signal` `bg-signal` `bg-signal-soft` `border-signal` | 只在示波屏里，表示“正在进行、正在点亮” |
| 高亮 | `bg-signal/15 outline-signal/60` | 原文对照里被摘录的那一句、被点中的单元格 |

风险等级五个家族，颜色、圆点、文字三重编码：

| 家族 | 文字 | 底 | 边 | 实心（圆点、环） | 屏上 |
|---|---|---|---|---|---|
| 重点 | `text-grade-high` | `bg-grade-high-bg` | `border-grade-high-border` | `bg-grade-high-solid` | `var(--scope-high)` |
| 疑似 | `text-grade-suspect` | `bg-grade-suspect-bg` | `border-grade-suspect-border` | `bg-grade-suspect-solid` | `var(--scope-suspect)` |
| 一般 | `text-grade-watch` | `bg-grade-watch-bg` | `border-grade-watch-border` | `bg-grade-watch-solid` | `var(--scope-watch)` |
| 通过 | `text-grade-ok` | `bg-grade-ok-bg` | `border-grade-ok-border` | `bg-grade-ok-solid` | `var(--scope-ok)` |
| 未定 | `text-grade-pending` | `bg-grade-pending-bg` | `border-grade-pending-border` | `bg-grade-pending-solid` | `var(--scope-pending)` |

状态永远三重编码，不只靠颜色。深色主题用同一套语义令牌换成深色取值，类名不变。

## 3. 字体

一套无衬线：`IBM Plex Sans`（拉丁字母与数字）+ `Noto Sans SC`（中文），随构建产物本地提供。

| 用途 | 字号 | 字重 | 写法 |
|---|---|---|---|
| 页面标题 | 26 | 600 | 用 `PageHeader`；内容的 h1 一律这一档，不允许与区块标题同级 |
| 区块标题 | 15 | 600 | `Panel` 的标题 |
| 内容区主标题 | 20 至 24 | 600 | 如项目名 24、知识条目名 20；只用于确实需要再分一层的地方 |
| 正文 | 14 | 400 | 行高 1.6 |
| 列表与表格 | 13 至 14 | 400 | 行高 40 |
| 辅助说明 | 12 | 400 | **下限 12，全站不允许 11px 及以下**（图内标注除外，见下） |
| 关键数字 | 36（大屏 48） | 600 | `text-kpi` `text-kpi-lg`，行高 1，字距收紧 |
| 英文与编号 | 12 | 500 | 全大写加 0.06em 字距，如 `E-021` |
| 图内标注 | 10.5 至 12 | 400 | 关系图谱、登录页示波屏里的节点标签与证据编号；这是图形的一部分，不是正文 |

**层级检查**：相邻两级必须拉开（26 / 15 / 14 / 12 是四个明确台阶）。改完页面跑 `node data/tmp/audit-pages.mjs`，它会量出每屏的字号分布——出现“页面标题与区块标题同号”或“11px 及以下正文”都算不合格。

数字一律 `tabular-nums`（`.num`）。不用宋体，不用等宽字体装“技术感”（证据编号用无衬线的等宽数字）。

## 4. 间距、圆角、阴影、动效

- 间距：4 的倍数。组内 8 至 12，区块之间 16 至 24，页面留白 24。
- 圆角：控件 6（`rounded-sm`），面板 10（`rounded-panel`），示波屏与弹层 14（`rounded-screen` / `rounded-lg`），标签胶囊 `rounded-full`。
- 阴影：面板一档 `shadow-card`，可点的面板悬停 `shadow-lift` 加上浮 2 像素，弹层 `shadow-popover`。不用光晕。
- 动效：进入 180 毫秒，状态变化 150 至 200 毫秒，缓出 `var(--ease-out)`。时间只花在状态变化与进入上。
- 焦点：2 像素主色描边加 2 像素偏移，键盘可到达每一个控件。

## 5. 布局

- 外壳：侧栏 236（可折叠为 72），顶栏 56，内容区最宽 1760、左右留白 24。页面不再写页头，标题在顶栏。
- 常用栅格：总览用 12 列；分析页左 7 列结论与关联组、右 5 列示波屏；详情抽屉宽 720 至 960。
- 三栏核对：左列表 340、中原文自适应、右详情 380。
- 表格：表头浅灰、行高 40、悬停浅灰、选中主色浅底。数字列右对齐。
- 两档分辨率都要过：1440×900 与 1920×1080。小屏（小于 1024）侧栏收成抽屉，多列改单列。

## 6. 组件

基础组件 `src/components/ui`（shadcn-vue）：

| 组件 | 用途 |
|---|---|
| Button | `default` 主操作、`outline` 次操作、`ghost` 行内操作、`destructive` 危险操作、`link` 文字链接；尺寸 `xs` `sm` `default` `lg` 与图标尺寸 |
| Input、Textarea、Select、Checkbox、Switch、Label | 表单 |
| Segmented | 两三个互斥选项 |
| Tabs | 页签；切换即内容切换 |
| Table | 列表 |
| Drawer | 详情与配置，保护焦点 |
| Dialog、AlertDialog | 确认与短表单；能用就地展开解决的不用对话框 |
| Alert | 一句话状态提示 |
| DescriptionList | 名称与取值成对 |
| Timeline | 事件 |
| Pagination、Skeleton、Tooltip、DropdownMenu | 辅助 |

图形组件 `src/components/viz`：

| 组件 | 用途 |
|---|---|
| `RelationGraph` | 关系图谱，画在示波屏上。四类节点、连线标线索数、`reveal` 逐步点亮、`active` 时连线流动 |
| `GradeRing` | 风险等级环：刻度盘的样子，弧长表示等级轻重 |
| `CategoryBars` | 九类特征命中分布，未分析的用虚线框 |
| `CountUp` | 关键数字滚动 |
| `EvidenceView` | 原文对照：正文一页、文档属性表、平台导出表，带高亮 |
| `ProgressSteps` | 分析进行中的七步进度 |
| `ReasoningTimeline` | 推理时间线：假设、取证、结论、待补 |

共享组件 `src/components/common`：`Panel`（带标题与操作区的面板）、`GradeBadge`、`StatusPill`、`EmptyState`、`ErrorNotice`、`CommandPalette`。

## 7. 状态

每个可交互的东西都要有：悬停、按下、禁用、加载、错误、空态。列表要有：加载骨架、空态、错误与重试、筛选后为空。三种状态的句式全站一致：

- 加载：骨架屏，不写“加载中”。
- 空：说清这里该有什么，给一个下一步动作。
- 出错：先说发生了什么，再说现在能做什么，带“重试”。

## 8. 禁止的做法

- 标题上方的小标签（eyebrow）、卡片套卡片、圆角盒子左侧的色条
- 印章、双线框、渐变文字、装饰性玻璃与模糊、光晕
- 用表情或 Unicode 符号当图标；图标统一用 `@lucide/vue`，线宽 1.75
- 页面里出现命令、路径、网址、接口名、英文枚举、UUID、模型编号（放进“技术详情”折叠区）
- 示波屏之外用信号青；红色用在“重点核查”和危险操作之外的地方
- 用语：不出现“演示、示例、样例”；系统做的事叫“分析”，人做的确认叫“复核”，一条异常叫“线索”，一组相关的投标人叫“关联组”；投标主体只叫“投标人”；最终文件叫“风险分析报告”；设置入口叫“配置”；外部数据模块叫“检索平台”

## 9. 怎么改

- 改颜色、圆角、阴影、字体：只改 `src/tokens.css`。
- 加组件：先看 `ui` 与 `viz` 有没有现成的；确实需要新组件时放进对应目录，并更新本章。
- 改了页面先截图自查：`node tools/shot.mjs --both 名字@路径`（在工程目录执行），两档分辨率都看一遍，报错与横向溢出为 0。
