import { useCallback, useEffect, useRef, useState } from 'react'
import { manufacturingApi } from '../../api/manufacturing'
import type { AuditRecord, Catalog, Issue, Overview } from '../../api/manufacturing'
import { createRecoveringReader } from '../../components/common/recoveringReader'
import type { RecoveringReadState } from '../../components/common/recoveringReader'

type Bootstrap = { readAt: string; catalog: Catalog; overview: Overview; issues: Issue[]; audits: AuditRecord[] }

async function readBootstrap(signal: AbortSignal): Promise<Bootstrap> {
  const [catalog, overview, issues, audits] = await Promise.all([
    manufacturingApi.catalog(signal), manufacturingApi.overview(signal),
    manufacturingApi.issues(signal), manufacturingApi.audit(signal),
  ])
  return { readAt: new Date().toISOString(), catalog: catalog.data, overview: overview.data, issues: issues.data, audits: audits.data }
}

export function useManufacturingBootstrap(enabled: boolean, section: string) {
  const [reader] = useState(() => createRecoveringReader<Bootstrap>())
  const [state, setState] = useState<RecoveringReadState<Bootstrap>>({ status: 'idle' })
  const latest = useRef(state)
  const suspended = useRef(false)
  const publish = useCallback((next: RecoveringReadState<Bootstrap>) => {
    latest.current = next
    setState(next)
  }, [])
  const load = useCallback(async () => {
    if (!enabled) return
    if (document.hidden) { suspended.current = true; return }
    suspended.current = false
    await reader.read(readBootstrap, publish)
  }, [enabled, reader, publish])
  useEffect(() => {
    const initial = window.setTimeout(() => void load(), 0)
    const resume = () => {
      if (!document.hidden && (suspended.current || (latest.current.status === 'error' && latest.current.transient))) void load()
    }
    const visibility = () => {
      if (document.hidden) {
        if (['loading', 'retrying', 'idle'].includes(latest.current.status)) {
          suspended.current = true
          reader.cancel()
          publish({ status: 'idle' })
        }
      } else resume()
    }
    document.addEventListener('visibilitychange', visibility)
    window.addEventListener('online', resume)
    window.addEventListener('pageshow', resume)
    return () => {
      window.clearTimeout(initial)
      reader.cancel()
      document.removeEventListener('visibilitychange', visibility)
      window.removeEventListener('online', resume)
      window.removeEventListener('pageshow', resume)
    }
  }, [section, load, reader, publish])
  return { state, load }
}
