import client from '../../api/client'

export const executionStages = {
  awaiting_route: '待关联工艺', in_process: '路线执行中', awaiting_release: '待提交放行',
  pending_review: '放行待核验', released: '已有有效放行', attention: '存在待处理项', unknown: '原记录待核查',
} as const
export type ExecutionStage = keyof typeof executionStages
export interface ExecutionItem {
  serial: string; product_id?: string; lot?: string; stage: ExecutionStage; problem: string
  route: {version_id: number; version_label: string; status: string; completed: boolean; completed_steps: number; total_steps: number} | null
  release: {id: number; status: string; effective_status: string; evidence_current: boolean} | null
  next_step: {id: string; name: string; kind: string; process_id: string; equipment_ids: string[]} | null
  issues: {kind: string; label: string; reason: string; href: string}[]
  order_source_current: boolean | null; order_link_id?: number; order_linked_at?: string
  trace_href: string; timeline_href: string; release_href?: string
}
export interface OrderExecutionResult {
  order_id: number; order_fingerprint: string; checked_at: string; registered_units: number
  stage_counts: Record<ExecutionStage, number>; changed_order_links: number; partial: boolean
  total: number; offset: number; has_more: boolean; items: ExecutionItem[]; basis: string
}
export const orderExecutionApi = {
  read: (id: number, q: string, stage: string, offset: number) =>
    client.get<OrderExecutionResult>(`/api/manufacturing/orders/${id}/execution`, {params: {q, stage, offset}}),
}
