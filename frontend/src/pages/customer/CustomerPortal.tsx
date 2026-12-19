import BrandLogo from '../../components/common/BrandLogo'
import { lazy,Suspense,useCallback, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { CustomerFailure, customerRequest } from '../../api/customer'
import type { CustomerDocument, CustomerDocuments, CustomerSession } from '../../api/customer'
import './CustomerPortal.css'
const CustomerShipmentTracking=lazy(()=>import('./CustomerShipmentTracking'))

const date = (v: string) => new Date(v).toLocaleString('zh-CN', { hour12: false })
const failure = (e: unknown) => e instanceof CustomerFailure ? e.message : '连接暂不可用，请重新读取；资料内容已收起。'

export default function CustomerPortal() {
  const [params, setParams] = useSearchParams(), selected = params.get('document') || '', q = params.get('q') || ''
  const offset = Math.min(5000, Math.max(0, Number(params.get('offset')) || 0))
  const [session, setSession] = useState<CustomerSession | null>(null), [list, setList] = useState<CustomerDocuments | null>(null), [detail, setDetail] = useState<CustomerDocument | null>(null)
  const [error, setError] = useState(''), [busy, setBusy] = useState(false), [loading, setLoading] = useState(true), [changing, setChanging] = useState(false)
  const epoch = useRef(0), mounted = useRef(true), expiry = useRef<number | undefined>(undefined)
  const update = (fields: Record<string, string>) => { const p = new URLSearchParams(params); Object.entries(fields).forEach(([k, v]) => v ? p.set(k, v) : p.delete(k)); setParams(p) }
  const clear = useCallback(() => { setList(null); setDetail(null); window.clearTimeout(expiry.current) }, [])
  const load = useCallback(async () => {
    const run = ++epoch.current; clear()
    if (document.hidden) return
    setLoading(true)
    try {
      const s = await customerRequest<CustomerSession>('/me')
      if (!mounted.current || run !== epoch.current) return
      setSession(s)
      if (s.user.password_change_required) { setChanging(true); setError(''); return }
      const [l, d] = await Promise.all([customerRequest<CustomerDocuments>('/documents?' + new URLSearchParams({ q, offset: String(offset) })), selected && /^[0-9a-f]{32}$/.test(selected) ? customerRequest<CustomerDocument>('/documents/' + selected) : Promise.resolve(null)])
      if (!mounted.current || run !== epoch.current) return
      setList(l); setDetail(d); setError(selected && !/^[0-9a-f]{32}$/.test(selected) ? '资料地址不完整，请从当前清单重新选择。' : '')
      const maxMs = Math.min(Date.parse(s.session_expires_at) - Date.parse(s.checked_at), d ? Date.parse(d.expires_at) - Date.parse(d.checked_at) : Infinity)
      if (maxMs <= 0) { clear(); setError('当前登录或资料有效期已结束，请重新读取。') }
      else expiry.current = window.setTimeout(() => { ++epoch.current; clear(); setError('当前登录或资料有效期已结束，请重新读取。') }, Math.min(maxMs, 2147483647))
    } catch (e) {
      if (mounted.current && run === epoch.current) { clear(); if (e instanceof CustomerFailure && e.status === 401) { setSession(null); setChanging(false); setError('') } else setError(failure(e)) }
    } finally { if (mounted.current && run === epoch.current) setLoading(false) }
  }, [clear, selected, q, offset])
  const conceal = useCallback(() => { ++epoch.current; clear(); setSession(null) }, [clear])
  useEffect(() => {
    mounted.current = true; void load()
    const visible = () => { conceal(); if (!document.hidden) void load() }
    const timer = window.setInterval(() => void load(), 15000)
    document.addEventListener('visibilitychange', visible); window.addEventListener('pageshow', visible); window.addEventListener('pagehide', conceal)
    return () => { mounted.current = false; conceal(); window.clearInterval(timer); document.removeEventListener('visibilitychange', visible); window.removeEventListener('pageshow', visible); window.removeEventListener('pagehide', conceal) }
  }, [load, clear, conceal])
  const login = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault(); const form = event.currentTarget, fields = new FormData(form); setBusy(true); setError('')
    try { await customerRequest('/login', { username: fields.get('username'), password: fields.get('password') }); form.reset(); await load() }
    catch (e) { setError(failure(e)) } finally { setBusy(false) }
  }
  const password = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault(); if (!session) return
    const form = event.currentTarget, f = new FormData(form); setBusy(true); setError('')
    if (f.get('new_password') !== f.get('confirm_password')) { setError('两次新密码输入不一致。'); setBusy(false); return }
    try { await customerRequest('/password', { old_password: f.get('old_password'), new_password: f.get('new_password') }, session.csrf); ++epoch.current; clear(); setSession(null); setChanging(false); form.reset(); setError('密码已更新，请使用新密码重新登录。') }
    catch (e) { setError(failure(e)) } finally { setBusy(false) }
  }
  const logout = async () => {
    if (!session) return
    setBusy(true)
    try { await customerRequest('/logout', {}, session.csrf); ++epoch.current; clear(); setSession(null); setChanging(false); setError('') }
    catch (e) { clear(); setError(failure(e)) } finally { setBusy(false) }
  }
  return <div className="hmc-page"><header className="hmc-brand"><BrandLogo /><div><strong>汇铭智造平台</strong><span>客户交付空间</span></div>{session && <div className="hmc-account"><span>{session.user.display_name}<small>{session.user.company}</small></span><button onClick={logout} disabled={busy}>退出登录</button></div>}</header>
    <main>{!session ? <section className="hmc-entry"><div className="hmc-intro"><h1>查阅您的<br />产品交付资料。</h1><p>按产品序列号查找，核对交付清单与放行日期。</p><div className="hmc-process"><span>产品身份</span><span>放行核验</span><span>交付资料</span></div></div><section className="hmc-login"><h2>客户登录</h2><p>请使用服务人员提供的客户账号。</p><form onSubmit={login}><label>客户登录名<input name="username" required minLength={3} maxLength={64} autoComplete="username" autoCapitalize="none" /></label><label>密码<input name="password" type="password" required maxLength={128} autoComplete="current-password" /></label>{error && <p className="hmc-error" role="alert">{error}</p>}<button className="hmc-primary" disabled={busy || loading}>{busy ? '正在登录…' : loading ? '正在核对登录…' : '登录交付空间'}</button></form></section></section> : changing ? <section className="hmc-password"><h1>{session.user.password_change_required ? '设置您自己的客户密码' : '修改客户密码'}</h1><p>至少15个字符。更新后所有客户登录都会退出，请重新登录。</p><form onSubmit={password}><label>当前密码<input name="old_password" type="password" required maxLength={128} autoComplete="current-password" /></label><label>新密码<input name="new_password" type="password" required minLength={15} maxLength={128} autoComplete="new-password" /></label><label>再次输入新密码<input name="confirm_password" type="password" required minLength={15} maxLength={128} autoComplete="new-password" /></label>{error && <p className="hmc-error" role="alert">{error}</p>}<button className="hmc-primary" disabled={busy}>{busy ? '更新中…' : '更新密码并退出登录'}</button>{!session.user.password_change_required && <button type="button" disabled={busy} onClick={() => { setChanging(false); setError(''); void load() }}>返回资料清单</button>}</form></section> : <><section className="hmc-heading"><div><h1>我的交付资料</h1><p>{session.user.company}</p></div><button onClick={() => { clear(); setChanging(true); setError('') }}>修改客户密码</button></section><form className="hmc-search" onSubmit={e => { e.preventDefault(); const value = String(new FormData(e.currentTarget).get('q') || '').trim(); if (q === value && !offset) void load(); else update({ q: value, offset: '' }) }}><label>查找资料<input name="q" key={q} defaultValue={q} maxLength={120} placeholder="资料编号、产品或序列号" /></label><button>查找</button><button type="button" onClick={() => void load()}>重新读取</button></form>{error && <p className="hmc-error" role="alert">{error} <button onClick={() => { update({ document: '' }); void load() }}>返回当前清单</button></p>}{loading && !list && <p role="status">正在读取当前授权资料…</p>}{list && <div className="hmc-documents"><aside aria-label="客户资料清单"><h2>可查阅 {list.total} 份</h2>{list.items.map(d => <button key={d.id} aria-pressed={selected === d.id} onClick={() => update({ document: d.id })}><small>{d.preview.document_reference}</small><strong>{d.preview.title}</strong><span>{d.preview.units.length} 个产品 / 有效至 {date(d.expires_at)}</span></button>)}{!list.items.length && <p>{offset ? '当前页没有资料，请返回上一页。' : '暂无可查阅的交付资料。如需资料，请联系服务人员核对交付安排。'}</p>}{(offset > 0 || list.has_more) && <nav aria-label="客户资料分页"><button disabled={!offset} onClick={() => update({ offset: String(Math.max(0, offset - list.limit)) })}>上一页</button><span>第 {Math.floor(offset / list.limit) + 1} 页</span><button disabled={!list.has_more || offset + list.limit > 5000} onClick={() => update({ offset: String(offset + list.limit) })}>下一页</button></nav>}</aside><section aria-label="客户交付资料详情">{detail ? <article className="hmc-paper"><header><span>汇铭 · 制造交付资料</span><span>{detail.preview.document_reference}</span></header><h2>{detail.preview.title}</h2><p className="hmc-recipient">交付对象：{detail.preview.recipient_label}</p>{detail.preview.note && <p>{detail.preview.note}</p>}{detail.preview.units.map(u => <section className="hmc-unit" key={u.serial}><h3>{u.product_family} · {u.product_name}</h3><dl><div><dt>产品编号</dt><dd>{u.product_id}</dd></div><div><dt>产品序列号</dt><dd>{u.serial}</dd></div><div><dt>放行核验日期</dt><dd>{u.release_date}</dd></div></dl></section>)}{detail.shipment_tracking&&<Suspense fallback={<p>正在打开逐件交付进展…</p>}><CustomerShipmentTracking key={detail.id} documentId={detail.id}/></Suspense>}<footer>资料有效至 {date(detail.expires_at)}<br />读取于 {date(detail.checked_at)}</footer></article> : <div className="hmc-empty"><h2>选择一份交付资料</h2><p>查看对应产品、序列号与放行核验日期。</p></div>}</section></div>}</>}
    </main><footer className="hmc-footer">汇铭智造平台 · 产品制造与交付</footer></div>
}
