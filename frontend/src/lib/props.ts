import { camelize, getCurrentInstance } from 'vue'

/**
 * 交给底层组件的属性：只包含调用方真正写了的那几项。
 *
 * 用来替换 `reactiveOmit(props, 'class')`。原来的写法把“声明了但没传”的属性也一并转交，
 * 而 Vue 对带布尔类型的属性有一条规则：没传就按 false 处理。于是 reka-ui 里
 * “勾选时等于什么值”（trueValue，默认 true）被悄悄改成了 false——
 * 没勾的复选框全被画成已勾，点一下也改不回来，批量复核实际上是坏的。
 * 同类写法在三十多个基础组件里都有（弹窗的 modal、开关的 modelValue 等都会被误传）。
 *
 * 这里以“调用方写了什么”为准：没写的一律不转交，让底层组件用自己的默认值。
 * 返回的对象可以 v-bind、可以 for...in，值是惰性读取的，随 props 变化。
 */
export function passedProps<const O extends string[], T extends object>(props: T, ...omit: O): Omit<T, 'class' | O[number]> {
  const instance = getCurrentInstance()
  const skip = new Set(['class', ...omit])
  const rawOf = (): Record<string, unknown> => (instance?.vnode.props ?? {}) as Record<string, unknown>

  const valueOf = (raw: Record<string, unknown>, rawKey: string): unknown => {
    const value = raw[rawKey]
    // 显式传 undefined 等同于没传
    if (value === undefined) return undefined
    const key = camelize(rawKey)
    const declared = Object.prototype.hasOwnProperty.call(props, key)
    return declared ? (props as Record<string, unknown>)[key] : value
  }
  const usable = (key: string): boolean => !skip.has(key) && valueOf(rawOf(), key) !== undefined

  const proxy: Record<string, unknown> = new Proxy({} as Record<string, unknown>, {
    ownKeys: () => Object.keys(rawOf()).filter(usable),
    getOwnPropertyDescriptor: (_target, key) => {
      const value = typeof key === 'string' && usable(key) ? valueOf(rawOf(), key) : undefined
      return value === undefined ? undefined : { configurable: true, enumerable: true, writable: true, value }
    },
    get: (_target, key) => (typeof key === 'string' && usable(key) ? valueOf(rawOf(), key) : undefined),
    has: (_target, key) => typeof key === 'string' && usable(key),
    set: () => true,
    deleteProperty: () => true,
  })
  return proxy as Omit<T, 'class' | O[number]>
}
