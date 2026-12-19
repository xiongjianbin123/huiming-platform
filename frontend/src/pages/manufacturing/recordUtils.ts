import { isAxiosError } from 'axios'
import { useRef } from 'react'

export const quantityText = (value: string | null | undefined) => value === null || value === undefined ? '未提供' : value.replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '')

export function useSubmission() {
  const attempt = useRef<{ hash: string; id: string } | null>(null)
  return (payload: object) => {
    const hash = JSON.stringify(payload)
    if (attempt.current?.hash !== hash) attempt.current = { hash, id: crypto.randomUUID() }
    return { ...payload, request_id: attempt.current.id }
  }
}

export const todayLocal = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}` }

export function submissionError(error: unknown, fallback: string) {
  if (isAxiosError(error)) {
    const detail = error.response?.data?.detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) return detail.map((item: { msg?: string }) => item.msg || '字段无效').join('；')
  }
  return fallback
}
