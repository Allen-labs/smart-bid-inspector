#!/usr/bin/env node
// 本机多轮页面性能基线：冷/热缓存、首个主要内容呈现、资源数与错误率。
// 密码只从 SBI_DEMO_PASSWORD 读取；结果不是生产 p95 认证。
import { spawn } from 'node:child_process'
import { mkdirSync, rmSync, writeFileSync } from 'node:fs'
import { homedir, tmpdir, platform, release, totalmem } from 'node:os'
import { join } from 'node:path'

const base = process.argv.find((x, i, a) => a[i - 1] === '--base') ?? 'http://127.0.0.1:8765'
const out = process.argv.find((x, i, a) => a[i - 1] === '--out') ?? 'data/tmp/performance.json'
const runs = Number(process.argv.find((x, i, a) => a[i - 1] === '--runs') ?? 5)
const user = process.argv.find((x, i, a) => a[i - 1] === '--user') ?? 'demo-admin'
const projectId = process.argv.find((x, i, a) => a[i - 1] === '--project-id') ?? process.env.SBI_PROJECT_ID ?? ''
const password = process.env.SBI_DEMO_PASSWORD
if (!password) throw new Error('请通过 SBI_DEMO_PASSWORD 提供本机验收账号密码')
if (!projectId) throw new Error('请通过 --project-id 或 SBI_PROJECT_ID 指定一个有已完成分析的项目')
const pages = [
  ['overview', '/'],
  ['analysis', `/projects/${projectId}/analysis`],
  ['report', `/projects/${projectId}/report`],
  ['compare', `/projects/${projectId}/analysis?view=compare`],
]
const chromePath = process.env.CHROME_PATH ?? join(homedir(), 'AppData', 'Local', 'ms-playwright', 'chromium-1234', 'chrome-win64', 'chrome.exe')
const port = 9400 + Math.floor(Math.random() * 400)
const profile = join(tmpdir(), `sbi-perf-${process.pid}`)
const chrome = spawn(chromePath, ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, '--no-first-run', '--disable-gpu', '--lang=zh-CN', 'about:blank'], { stdio: 'ignore' })
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
let ws
let seq = 0
const pending = new Map()
const errors = []
const send = (method, params = {}) => new Promise((resolve, reject) => {
  const id = ++seq
  pending.set(id, { resolve, reject })
  ws.send(JSON.stringify({ id, method, params }))
})
async function connect(url) {
  ws = new WebSocket(url)
  await new Promise((resolve, reject) => { ws.addEventListener('open', resolve); ws.addEventListener('error', reject) })
  ws.addEventListener('message', (event) => {
    const m = JSON.parse(event.data)
    if (!m.id) {
      if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails?.text ?? '页面异常')
      if (m.method === 'Network.responseReceived' && m.params.response?.status >= 400) errors.push(`HTTP ${m.params.response.status}`)
      return
    }
    const waiter = pending.get(m.id)
    if (!waiter) return
    pending.delete(m.id)
    if (m.error) waiter.reject(new Error(m.error.message))
    else waiter.resolve(m.result)
  })
}
async function target() {
  for (let i = 0; i < 60; i++) {
    try {
      const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()
      const page = list.find((item) => item.type === 'page')
      if (page) return page
    } catch {}
    await sleep(250)
  }
  throw new Error('Chrome 未启动')
}
async function login() {
  const response = await fetch(`${base}/api/auth/login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username: user, password }) })
  if (!response.ok) throw new Error(`登录失败：${response.status}`)
  return (response.headers.getSetCookie?.() ?? []).map((line) => {
    const [pair] = line.split(';')
    const index = pair.indexOf('=')
    return { name: pair.slice(0, index), value: pair.slice(index + 1), path: '/' }
  })
}
async function measure(path, cold) {
  errors.length = 0
  if (cold) await send('Network.clearBrowserCache')
  await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false })
  const started = performance.now()
  await send('Page.navigate', { url: `${base}${path}` })
  let ready = false
  for (let i = 0; i < 200; i++) {
    const result = await send('Runtime.evaluate', {
      expression: `(() => { const m=document.querySelector('main'); return document.readyState==='complete' && m && (m.innerText||'').trim().length>200 })()`,
      returnByValue: true,
    })
    if (result.result.value) { ready = true; break }
    await sleep(50)
  }
  if (!ready) throw new Error(`页面未及时出现主要内容：${path}`)
  const readyMs = Math.round(performance.now() - started)
  const metrics = await send('Runtime.evaluate', {
    expression: `(() => { const n=performance.getEntriesByType('navigation')[0]; const r=performance.getEntriesByType('resource'); return { dcl: n?Math.round(n.domContentLoadedEventEnd):null, load: n?Math.round(n.loadEventEnd):null, resources:r.length, transfer:r.reduce((s,x)=>s+(x.transferSize||0),0), fonts:document.fonts.status } })()`,
    returnByValue: true,
  })
  return { readyMs, ...metrics.result.value, errors: [...new Set(errors)] }
}
function stats(values) {
  const sorted = values.map((item) => item.readyMs).sort((a, b) => a - b)
  const mid = Math.floor(sorted.length / 2)
  return {
    n: sorted.length,
    p50: sorted.length % 2 ? sorted[mid] : Math.round((sorted[mid - 1] + sorted[mid]) / 2),
    p95: sorted[Math.max(0, Math.ceil(sorted.length * 0.95) - 1)],
    max: sorted.at(-1),
    errors: values.filter((item) => item.errors.length).length,
  }
}
try {
  const page = await target()
  await connect(page.webSocketDebuggerUrl)
  await send('Page.enable')
  await send('Runtime.enable')
  await send('Network.enable')
  for (const cookie of await login()) await send('Network.setCookie', { ...cookie, domain: new URL(base).hostname })
  const result = { generatedAt: new Date().toISOString(), environment: { base, viewport: '1440x900', platform: `${platform()} ${release()}`, memoryGB: Math.round(totalmem() / 1024 ** 3), note: '本机单浏览器测点；不是生产环境，不等同全链路处理耗时' }, pages: {} }
  for (const [name, path] of pages) {
    const measurements = []
    for (let i = 0; i < runs; i++) measurements.push(await measure(path, i === 0))
    result.pages[name] = { cold: stats(measurements.slice(0, 1)), warm: stats(measurements.slice(1)), measurements }
    console.log(name, `cold=${measurements[0].readyMs}ms`, `warm-p50=${result.pages[name].warm.p50}ms`, `warm-p95=${result.pages[name].warm.p95}ms`, `errors=${measurements.filter(x=>x.errors.length).length}`)
  }
  mkdirSync(join(out, '..'), { recursive: true })
  writeFileSync(out, JSON.stringify(result, null, 2))
} finally {
  try { ws?.close() } catch {}
  chrome.kill()
  await sleep(300)
  try { rmSync(profile, { recursive: true, force: true }) } catch {}
}
