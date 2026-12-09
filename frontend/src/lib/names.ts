/** 投标人名称的短名：图谱、环形图这类窄画面里排不下全称时用。全称始终写在悬停提示与线索里。 */

const REGION =
  /^(?:中国|中华人民共和[国]|北京|上海|天津|重庆|河北|山西|辽宁|吉林|黑龙江|江苏|浙江|安徽|福建|江西|山东|河南|湖北|湖南|广东|海南|四川|贵州|云南|陕西|甘肃|青海|台湾|内蒙古|广西|西藏|宁夏|新疆|香港|澳门)/
const SUFFIX = /(?:股份有限公司|有限责任公司|集团有限公司|合伙企业.*|事务所|有限公司|公司|集团)$/

/** 去掉地名、括号与“有限公司”：上海甲辰照明工程有限公司 → 甲辰照明工程 */
export function coreOf(name: string): string {
  const base = name.replace(/[（(].*?[)）]/g, '').trim()
  const region = base.match(REGION)?.[0] ?? ''
  let core = base.slice(region.length)
  // 市辖区、区县、县级市：如“浦东新区”“昆山市”“徐汇区”
  core = core.replace(/^[^市区县新区]{2,5}(?:新区|开发区|区|县|市)/, '')
  core = core.replace(SUFFIX, '')
  return core || base
}

/** 每家的短名取前四位；两家的短名相同时把地名留住，免得分不清。返回 id → 短名。 */
export function shortNames(nodes: Array<{ id: string; label: string }>, width = 4): Record<string, string> {
  const cores = nodes.map((node) => coreOf(node.label))
  const base = cores.map((core) => core.slice(0, width) || '')
  const out: Record<string, string> = {}
  nodes.forEach((node, index) => {
    const clash = base.filter((short) => short === base[index]).length > 1
    const region = node.label.match(REGION)?.[0] ?? ''
    out[node.id] = clash ? `${region}${base[index]}`.slice(0, width + 2) : base[index]
  })
  return out
}
