/**
 * 对话文本的清洗：模型偶尔仍会输出 Markdown，界面上只呈现纯文本。
 * 对话线程与“会话记录”共用这一份，历史里存下的旧回答也不会露出 ## 与表格。
 */

/** 去掉 Markdown 记号，表格折成一行一条 */
export function plainText(text: string): string {
  return tableToLines(
    text
      .replace(/\*\*([^*]+)\*\*/g, '$1')
      .replace(/\*([^*]+)\*/g, '$1')
      .replace(/#{1,6}\s*/g, '')
      .trim(),
  )
}

/**
 * 分隔行（|---|---|）直接丢掉，数据行把竖线换成“｜”并去掉空单元格。
 * 紧挨着分隔行的上一行是表头：表头只说明列，不留；正文里一条一行的纯文本才可读。
 */
export function tableToLines(text: string): string {
  const out: string[] = []
  const lines = text.split('\n')
  const isDivider = (line: string) => /^\|?[\s:|-]+\|?$/.test(line) && line.includes('-')
  for (let index = 0; index < lines.length; index += 1) {
    const rawLine = lines[index]!
    const line = rawLine.trim()
    if (!line.includes('|')) {
      out.push(rawLine)
      continue
    }
    if (isDivider(line)) continue
    // 表头：下一行是分隔行
    if (isDivider(lines[index + 1]?.trim() ?? '')) continue
    const cells = line
      .split('|')
      .map((cell) => cell.trim())
      .filter(Boolean)
    if (cells.length >= 2) out.push('· ' + cells.join(' ｜ '))
    else if (cells.length === 1) out.push(cells[0]!)
  }
  return out.join('\n')
}
