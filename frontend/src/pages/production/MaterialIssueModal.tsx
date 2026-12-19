import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Checkbox, Empty, Input, Modal, Select, Spin, Tag } from 'antd'
import { ReloadOutlined } from '@ant-design/icons'
import client from '../../api/client'
import { allocationTotal, amountText, scaledAmount, issueError } from './issueAmounts'
import './MaterialIssueModal.css'
import MaterialIssueQuality from './MaterialIssueQuality'
import type { QualityCheck } from './MaterialIssueQuality'

type Source = { id: number; 领料单号?: string | null; 生产订单号?: string | null; 物料编码?: string | null; 物料名称?: string | null; 领料数量?: string | null; 实领数量?: string | null; 单据状态?: string; 仓库?: string | null; 仓库名称?: string | null; 仓库编码?: string | null; 库位?: string | null; 单位?: string | null; 现有数量?: string | null; 可用库存?: string | null; 冻结数量?: string | null }
type Actor = { id: number; username: string; name: string }
type Receipt = { id: number; request_key: string; quantity: string; unit: string; occurred_at: string; actor: Actor; basis: string; requisition_after: Source; quality?: QualityCheck; allocations: { quantity: string; before: Source; after: Source }[] }
type Event = { id: number; action: string; occurred_at: string; actor: Actor; before: Source | null; after: Source }
type Preview = { request_key: string; requisition: Source; quantity: string | null; expected_fingerprint: string; eligible: boolean; reasons: string[]; basis: string; quality: QualityCheck; receipt: Receipt | null; positions: { source: Source; issue_capacity:string|null; warehouse_key: string; errors: string[] }[]; history: { total: number; items: Event[]; has_earlier: boolean } }
type IssueBody = { request_key: string; expected_fingerprint: string; unit_confirmed: boolean; allocations: { inventory_id: number; quantity: string }[] }
const format = (value: unknown) => { const parsed = scaledAmount(value); return parsed === null ? '待核实' : amountText(parsed) }
const eventNames: Record<string, string> = { create: '建立草稿', edit: '修改草稿', audit: '审核', un_audit: '撤回审核', void: '作废', issue: '确认发料', return_frozen: '退料进入冻结库存' }
const dateText = (value: string) => new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })

export default function MaterialIssueModal({ id, onClose, onDone }: { id: number; onClose: () => void; onDone: () => void }) {
  const [preview, setPreview] = useState<Preview | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [warehouse, setWarehouse] = useState<string | undefined>()
  const [values, setValues] = useState<Record<number, string>>({})
  const [checked, setChecked] = useState(false)
  const [pending, setPending] = useState(false)
  const [unknown, setUnknown] = useState(false)
  const [stale, setStale] = useState(false)
  const [receipt, setReceipt] = useState<Receipt | null>(null)
  const [readBusy, setReadBusy] = useState(false)
  const requestKey = useRef<string | null>(null)
  const lockedRequest = useRef<IssueBody | null>(null)
  const mounted = useRef(true)
  useEffect(() => { mounted.current = true; return () => { mounted.current = false } }, [])
  useEffect(() => {
    const controller = new AbortController()
    client.get<Preview>(`/api/material-requisitions/${id}/issue-preview`, { signal: controller.signal, timeout: 15000, quietConnectionErrors: true })
      .then(response => {
        if (controller.signal.aborted) return
        const data = response.data
        setPreview(data); setReceipt(data.receipt); requestKey.current = data.request_key
        const groups = [...new Set(data.positions.filter(p => !p.errors.length).map(p => p.warehouse_key))]
        setWarehouse(data.requisition.仓库 && groups.length === 1 ? groups[0] : undefined)
      }).catch(error => { if (!controller.signal.aborted) setError(issueError(error.response?.data?.detail, '原单与库存未读取，请重新读取')) })
    return () => controller.abort()
  }, [id, attempt])
  const refresh = () => {
    if (pending || unknown) return
    setPreview(null); setError(''); setReceipt(null); setValues({}); setChecked(false); setStale(false)
    lockedRequest.current = null; requestKey.current = null; setAttempt(v => v + 1)
  }
  const groups = new Map<string, string>()
  preview?.positions.filter(p => !p.errors.length).forEach(p => groups.set(p.warehouse_key, `${p.source.仓库名称 || p.source.仓库编码} ${p.source.仓库编码 ? `（${p.source.仓库编码}）` : ''}`))
  const positions = preview?.positions.filter(p => p.warehouse_key === warehouse) ?? []
  const total = allocationTotal(Object.values(values))
  const required = scaledAmount(preview?.quantity)
  const selected = positions.filter(p => (scaledAmount(values[p.source.id] ?? '') ?? 0n) > 0n)
  const valid = Boolean(preview?.eligible && preview.quality?.readable && requestKey.current && warehouse && required !== null && total === required && selected.length && selected.length <= 100 && selected.every(p => !p.errors.length && scaledAmount(values[p.source.id]) !== null && (scaledAmount(values[p.source.id]) ?? 0n) <= (scaledAmount(p.issue_capacity) ?? -1n)) && new Set(selected.map(p => p.source.单位)).size === 1 && checked && !stale)
  const submit = async (reuse = false) => {
    if (pending) return
    const body = reuse ? lockedRequest.current : preview && valid ? { request_key: requestKey.current!, expected_fingerprint: preview.expected_fingerprint, unit_confirmed: checked, allocations: selected.map(p => ({ inventory_id: p.source.id, quantity: amountText(scaledAmount(values[p.source.id])!) })) } : null
    if (!body) return
    lockedRequest.current = body; setPending(true); setError('')
    try {
      const result = await client.post<{ receipt: Receipt; replayed: boolean; history: Preview['history'] }>(`/api/material-requisitions/${id}/issue`, body)
      if (mounted.current) {
        setReceipt(result.data.receipt)
        setPreview(previous => previous && ({ ...previous, requisition: result.data.receipt.requisition_after, history: result.data.history }))
        setUnknown(false); onDone()
      }
    } catch (error: unknown) {
      if (!mounted.current) return
      const value = error as { response?: { status?: number; data?: { detail?: unknown } } }
      const uncertain = !value.response || (value.response.status ?? 500) >= 500
      setUnknown(uncertain); setStale(!uncertain)
      setError(uncertain ? '发料提交结果尚未确认。请先查询回执；未查到时只能按原请求人工重试，分配保持锁定。' : issueError(value.response?.data?.detail, '本次发料未完成，请重新读取并核对'))
    } finally { if (mounted.current) setPending(false) }
  }
  const checkReceipt = async () => {
    setReadBusy(true)
    try {
      const result = await client.get<{ receipt: Receipt | null; history: Preview['history'] }>(`/api/material-requisitions/${id}/issue-receipt`, { timeout: 15000, quietConnectionErrors: true })
      if (!mounted.current) return
      if (result.data.receipt) {
        const found = result.data.receipt
        setReceipt(found)
        setPreview(previous => previous && ({ ...previous, requisition: found.requisition_after, history: result.data.history }))
        setUnknown(false); setError(''); onDone()
      }
      else setError('当前未查到回执，仍不能认定原请求已经停止。可按原确认请求人工重试，分配不会改变。')
    } catch { if (mounted.current) setError('回执暂时无法读取，请稍后再次查询；没有自动重复发料') }
    finally { if (mounted.current) setReadBusy(false) }
  }
  const fillRemaining = (stock: Source) => {
    if (required === null || total === null) return
    const existing = scaledAmount(values[stock.id] || '0') ?? 0n
    const remaining = required - total + existing
    const capacity = [scaledAmount(positions.find(p => p.source.id === stock.id)?.issue_capacity)]
    if (capacity.some(v => v === null) || remaining <= 0n) return
    const minimum = capacity.reduce<bigint>((min, v) => v! < min ? v! : min, remaining)
    setValues(previous => ({ ...previous, [stock.id]: amountText(minimum) })); setChecked(false)
  }
  return <Modal open title="核对库存与发料回执" width={980} footer={null} onCancel={onClose} closable={!pending} keyboard={!pending} maskClosable={false} className="material-issue-modal">
    <section className="material-issue" aria-label="核对库存与发料回执">
      <header><div><h2>{preview?.requisition.领料单号 || `领料单 #${id}`}</h2><p>{preview?.requisition.物料编码} {preview?.requisition.物料名称}</p></div><Button icon={<ReloadOutlined />} onClick={refresh} disabled={pending || unknown}>重新核对</Button></header>
      {error && <Alert type={unknown ? 'warning' : 'error'} title={unknown ? '提交结果待确认' : '当前操作需核对'} description={error} />}
      {!preview && !error ? <div className="material-issue-loading"><Spin /><p>正在读取原单与库存位置…</p></div> : preview && <>
        <aside className="material-issue-basis"><p>{preview.basis}</p><small>原单状态：{preview.requisition.单据状态} · 原单仓库：{preview.requisition.仓库 || '未登记，请明确选择'}</small></aside>
        <MaterialIssueQuality value={receipt ? receipt.quality : preview.quality} frozen={!!receipt} selectedIds={receipt?.allocations.map(a => a.before.id)} />
        {receipt ? <div className="material-issue-receipt"><header><h3>ERP 发料回执 #{receipt.id}</h3><Tag color="success">已有账面发料记录</Tag></header><p>{dateText(receipt.occurred_at)}（北京时间） · {receipt.actor.name || receipt.actor.username}</p><strong>{format(receipt.quantity)} <small>{receipt.unit}</small></strong>{receipt.allocations.map(a => <article key={a.before.id}><h4>{a.before.仓库名称 || a.before.仓库编码} / {a.before.库位 || '库位未登记'}</h4><p>本位置发料 {format(a.quantity)} {receipt.unit}</p><p>可用库存 {format(a.before.可用库存)} → {format(a.after.可用库存)} {receipt.unit}</p><p>现有库存 {format(a.before.现有数量)} → {format(a.after.现有数量)} {receipt.unit}</p></article>)}<p className="material-issue-note">回执保留原数量、位置与操作账号；不会因再次点击而重复扣库。</p></div> : preview.requisition.单据状态 === '已领料' ? <div className="material-issue-receipt"><Tag>历史原单</Tag><h3>已领料原记录</h3><p>原单登记实领数量 {format(preview.requisition.实领数量)}；原单仓库 {preview.requisition.仓库 || '未登记'}。</p><p className="material-issue-note">该原记录没有平台发料回执，历史库位分配与库存变化待核实。保留导入状态，未补造历史，也不会再次扣库。</p></div> : <>
          {preview.reasons.length > 0 && <Alert type="warning" title="当前不能发料" description={<ul>{preview.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul>} />}
          <div className="material-issue-totals"><div><span>本单发料数量</span><strong>{format(preview.quantity)}</strong></div><div><span>已分配合计</span><strong>{total === null ? '输入待核实' : amountText(total)}</strong></div><div><span>尚需分配</span><strong>{required === null || total === null ? '待核实' : amountText(required - total)}</strong></div></div>
          <label className="material-issue-warehouse">发料仓库<Select aria-label="选择发料仓库" placeholder="明确选择发料仓库" value={warehouse} disabled={pending || unknown} options={[...groups].map(([value, label]) => ({ value, label }))} onChange={value => { setWarehouse(value); setValues({}); setChecked(false) }} /></label>
          {!positions.length ? <Empty description={groups.size ? '请选择仓库后分配库存位置' : '没有可核实的库存位置，请先检查原单与 ERP 库存'} /> : <div className="material-issue-positions">{positions.map(p => <article key={p.source.id}><div><h3>{p.source.库位 || '库位未登记'} <small>库存记录 #{p.source.id}</small></h3><p>{p.source.仓库名称 || p.source.仓库编码} · 数量单位 {p.source.单位 || '待核实'}</p><p>现有 {format(p.source.现有数量)} / 可用 {format(p.source.可用库存)} / 冻结 {format(p.source.冻结数量)}</p><p>扣除冻结后的可发上限：{format(p.issue_capacity)} {p.source.单位}</p>{p.errors.length > 0 && <p className="material-issue-note">{p.errors.join('；')}</p>}</div><div className="material-issue-input"><Input aria-label={`库存 ${p.source.id} 分配数量`} inputMode="decimal" placeholder="本位置分配数量" value={values[p.source.id] || ''} disabled={pending || unknown || p.errors.length > 0} onChange={e => { setValues(previous => ({ ...previous, [p.source.id]: e.target.value })); setChecked(false) }} /><Button onClick={() => fillRemaining(p.source)} disabled={pending || unknown || p.errors.length > 0}>填入剩余数量</Button></div></article>)}</div>}
          <Checkbox checked={checked} disabled={pending || unknown} onChange={e => setChecked(e.target.checked)}>已核对本单数量单位与所选仓库、库位</Checkbox>
          <div className="material-issue-actions">{unknown ? <><Button onClick={checkReceipt} loading={readBusy}>查询发料回执</Button><Button onClick={() => submit(true)} loading={pending} disabled={readBusy}>按原请求重试</Button></> : <Button type="primary" onClick={() => submit()} loading={pending} disabled={!valid}>确认 ERP 发料</Button>}</div>
        </>}
        <details className="material-issue-history"><summary>操作历史（{preview.history.total}）</summary>{preview.history.has_earlier && <p>显示最近30次，原完整历史保留。</p>}{preview.history.items.length ? preview.history.items.map(item => <div key={item.id}><b>{eventNames[item.action] || item.action}</b><span>{dateText(item.occurred_at)} · {item.actor.name || item.actor.username}</span>{item.before && <small>状态 {item.before.单据状态} → {item.after.单据状态}</small>}</div>) : <p>该历史导入单据尚无平台操作记录；未补造审核或发料记录。</p>}</details>
      </>}
    </section>
  </Modal>
}
