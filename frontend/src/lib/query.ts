import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'

// 服务端数据统一走 vue-query：缓存、失效、加载与错误状态都有现成约定
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 10_000,
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
})

export const queryPlugin = VueQueryPlugin
