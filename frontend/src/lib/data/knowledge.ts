/**
 * 知识库数据源：返回知识库夹具的深拷贝，避免页面交互修改源对象。
 */
import { KNOWLEDGE_BASE } from '@/fixtures/knowledge'
import type { KnowledgeSource } from '@/lib/types/knowledge-base'

export const knowledgeSource: KnowledgeSource = {
  async getBase() {
    return structuredClone(KNOWLEDGE_BASE)
  },
}
