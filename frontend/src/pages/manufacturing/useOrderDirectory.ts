import {useEffect, useState} from 'react'
import {manufacturingApi} from '../../api/manufacturing'

type Result = Awaited<ReturnType<typeof manufacturingApi.orders>>['data']

export function useOrderDirectory(q: string, offset: number, refresh: number, enabled = true) {
  const key = JSON.stringify([q, offset, refresh, enabled])
  const [result, setResult] = useState<{key: string; data?: Result; error?: string} | null>(null)
  useEffect(() => {
    if (!enabled) return
    let active = true
    manufacturingApi.orders(q, offset).then(response => {
      if (active) setResult({key, data: response.data})
    }).catch(() => {
      if (active) setResult({key, error: 'ERP 订单目录暂不可读取，请重新读取。'})
    })
    return () => {active = false}
  }, [q, offset, refresh, enabled, key])
  return result?.key === key ? result : null
}
