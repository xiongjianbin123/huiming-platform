import { useCallback, useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { wmsAuthApi } from '../../api/wmsAuth'
import { getToken } from '../../api/wmsAuthStorage'
import type { WmsAuthUser } from '../../api/wmsAuthStorage'
import { StaffIdentity } from './staffIdentityContext'

export default function StaffBoundary({ children }: { children: ReactNode }) {
  const location = useLocation(), epoch = useRef(0)
  const [user, setUser] = useState<WmsAuthUser | null>(null), [error, setError] = useState('')
  const check = useCallback(async () => {
    const run = ++epoch.current
    if (!getToken() || document.hidden) { setUser(null); return }
    try { const r = await wmsAuthApi.me(); if (run === epoch.current) { setUser(r.data.user || r.data); setError('') } }
    catch { if (run === epoch.current) { setUser(null); setError('当前员工身份暂不可核对，请重新读取。') } }
  }, [])
  const invalidate = useCallback(() => { ++epoch.current; setUser(null) }, [])
  useEffect(() => {
    const visible = () => { invalidate(); if (!document.hidden) void check() }
    const initial = window.setTimeout(() => void check(), 0); const timer = window.setInterval(() => void check(), 15000)
    document.addEventListener('visibilitychange', visible); window.addEventListener('pageshow', visible); window.addEventListener('pagehide', invalidate)
    return () => { invalidate(); window.clearTimeout(initial); window.clearInterval(timer); document.removeEventListener('visibilitychange', visible); window.removeEventListener('pageshow', visible); window.removeEventListener('pagehide', invalidate) }
  }, [check, invalidate])
  if (!getToken()) return <Navigate to={'/wms/login?return=' + encodeURIComponent(location.pathname + location.search)} replace />
  if (!user) return <section className="hm-page-state" role={error ? 'alert' : 'status'}><h2>{error || '正在核对员工登录'}</h2>{error && <button onClick={() => void check()}>重新读取登录身份</button>}</section>
  return <StaffIdentity.Provider value={user}>{children}</StaffIdentity.Provider>
}
