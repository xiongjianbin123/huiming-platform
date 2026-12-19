import type { DeliveryPreview } from '../pages/manufacturing/deliveryTypes'
export interface CustomerUser { username: string; display_name: string; company: string; valid_until: string; password_change_required: boolean }
export interface CustomerSession { user: CustomerUser; csrf: string; session_expires_at: string; checked_at: string }
export interface CustomerDocument { shipment_tracking?: boolean; id: string; preview: DeliveryPreview; published_at: string; expires_at: string; checked_at: string }
export interface CustomerDocuments { items: CustomerDocument[]; total: number; offset: number; limit: number; has_more: boolean; checked_at: string }
export class CustomerFailure extends Error {
  status: number
  constructor(status: number, detail: string) { super(detail); this.status = status }
}
export async function customerRequest<T>(path: string, body?: unknown, csrf?: string): Promise<T> {
  const controller = new AbortController(), timer = window.setTimeout(() => controller.abort(), 15000)
  try {
    const r = await fetch('/api/customer' + path, { method: body === undefined ? 'GET' : 'POST', credentials: 'same-origin', cache: 'no-store', signal: controller.signal,
      headers: { ...(body === undefined ? {} : { 'Content-Type': 'application/json' }), ...(csrf ? { 'X-Customer-CSRF': csrf } : {}) }, body: body === undefined ? undefined : JSON.stringify(body) })
    const data = await r.json()
    if (!r.ok) throw new CustomerFailure(r.status, typeof data.detail === 'string' ? data.detail : '输入内容不完整，请核对后重试。')
    return data as T
  } finally { window.clearTimeout(timer) }
}
