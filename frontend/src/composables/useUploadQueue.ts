import { useQueryClient } from '@tanstack/vue-query'
import { computed, onScopeDispose, reactive, type MaybeRefOrGetter, toValue } from 'vue'

import { errorText } from '@/lib/api'
import { uploadDocument, type UploadHandle } from '@/lib/api/project'
import { isAccepted } from '@/lib/format'
import type { DocumentRole } from '@/lib/types'

export type TaskStatus = 'waiting' | 'uploading' | 'done' | 'duplicate' | 'failed' | 'cancelled'

export interface UploadTask {
  id: number
  fileName: string
  size: number
  percent: number
  status: TaskStatus
  message: string
  file: File | null
  handle: UploadHandle | null
  /** 这个文件传到哪个区、哪一家投标人名下：重试时不再需要外部再传一遍 */
  role: DocumentRole
  bidderId: string | null
  /** 展示用：文件夹拖入时属于哪一家 */
  group: string | null
  /** 这份文件作为同一份材料的第几版；覆盖旧版时 > 1 */
  version: number
  /** 材料标题；重新上传时沿用原材料的标题，分析按“角色 + 投标人 + 标题”认同一份 */
  title: string | null
}

const MAX_BYTES = 100 * 1024 * 1024 // 与后端一致
const STAY_MS = 6000 // 上传成功的条目停留一会儿再消失；失败的留着，等人处理
const CONCURRENCY = 3 // 同时传三份：整文件夹拖入时十几份文件不至于排成一条长队

let sequence = 0

/** 一个上传区一个队列：文件排队上传并显示进度，完成后刷新项目的材料数据。 */
export function useUploadQueue(projectId: MaybeRefOrGetter<string>) {
  const queryClient = useQueryClient()
  const tasks = reactive<UploadTask[]>([])
  const waiting: UploadTask[] = []
  const timers = new Set<number>()
  let running = 0

  function refresh() {
    const id = toValue(projectId)
    void queryClient.invalidateQueries({ queryKey: ['project', id] })
    void queryClient.invalidateQueries({ queryKey: ['projects'] })
  }

  function dismiss(id: number) {
    const index = tasks.findIndex((task) => task.id === id)
    if (index >= 0) tasks.splice(index, 1)
  }

  function schedule(task: UploadTask) {
    const timer = window.setTimeout(() => {
      timers.delete(timer)
      dismiss(task.id)
    }, STAY_MS)
    timers.add(timer)
  }

  async function run(task: UploadTask) {
    if (!task.file) return
    task.status = 'uploading'
    task.percent = 0
    task.handle = uploadDocument(
      toValue(projectId),
      task.file,
      task.role,
      task.bidderId,
      (percent) => {
        task.percent = percent
      },
      { version: task.version, title: task.title ?? undefined },
    )
    try {
      const result = await task.handle.promise
      task.percent = 100
      task.status = result.duplicate ? 'duplicate' : 'done'
      task.message = result.duplicate
        ? '名下已有内容相同的文件，未重复保存'
        : result.document.page_count
          ? `已上传，共 ${result.document.page_count} 页`
          : '已上传'
      task.file = null
      schedule(task)
    } catch (error) {
      const cancelled = (task.status as TaskStatus) === 'cancelled' // 取消是 abort() 触发的，状态已被改写
      task.status = cancelled ? 'cancelled' : 'failed'
      task.message = cancelled ? '已取消' : errorText(error)
    } finally {
      task.handle = null
    }
    refresh()
  }

  function pump() {
    while (running < CONCURRENCY && waiting.length) {
      const task = waiting.shift()!
      running += 1
      void run(task).finally(() => {
        running -= 1
        pump()
      })
    }
  }

  /** 把文件排进队列。group 只用于展示（文件夹拖入时是哪一家），不影响上传。 */
  function upload(
    files: File[],
    role: DocumentRole,
    bidderId: string | null = null,
    group: string | null = null,
    options: { version?: number; title?: string | null } = {},
  ) {
    for (const file of files) {
      const task: UploadTask = {
        id: ++sequence,
        fileName: file.name,
        size: file.size,
        percent: 0,
        status: 'waiting',
        message: '排队中',
        file,
        handle: null,
        role,
        bidderId,
        group,
        version: options.version ?? 1,
        title: options.title ?? null,
      }
      tasks.push(task)

      let rejected = ''
      if (!isAccepted(file.name)) rejected = '不支持的文件格式，已跳过'
      else if (file.size === 0) rejected = '文件是空的，已跳过'
      else if (file.size > MAX_BYTES) rejected = '文件超过 100 MB，请拆分后再上传'
      if (rejected) {
        task.status = 'failed'
        task.message = rejected
        task.file = null
        continue
      }
      waiting.push(task)
    }
    pump()
  }

  /** 失败重试：目标区与投标人已经记在任务里，不用再传。 */
  function retry(id: number) {
    const task = tasks.find((item) => item.id === id)
    if (!task?.file) return
    task.status = 'waiting'
    task.message = '排队中'
    waiting.push(task)
    pump()
  }

  function cancel(id: number) {
    const task = tasks.find((item) => item.id === id)
    if (!task) return
    if (task.handle) {
      task.status = 'cancelled'
      task.handle.abort()
    } else {
      const index = waiting.indexOf(task)
      if (index >= 0) waiting.splice(index, 1)
      task.status = 'cancelled'
      task.message = '已取消'
    }
  }

  /** 把已经处理完的记录清掉（成功的、重复的、取消的）。失败的留着等人处理。 */
  function clearFinished() {
    for (const task of [...tasks]) {
      if (task.status === 'done' || task.status === 'duplicate' || task.status === 'cancelled') dismiss(task.id)
    }
  }

  const summary = computed(() => {
    const total = tasks.length
    const active = tasks.filter((task) => task.status === 'waiting' || task.status === 'uploading').length
    const failed = tasks.filter((task) => task.status === 'failed').length
    const done = tasks.filter((task) => task.status === 'done' || task.status === 'duplicate').length
    return { total, active, failed, done }
  })

  onScopeDispose(() => {
    for (const timer of timers) window.clearTimeout(timer)
    timers.clear()
    for (const task of tasks) task.handle?.abort()
  })

  return { tasks, summary, upload, retry, cancel, dismiss, clearFinished }
}
