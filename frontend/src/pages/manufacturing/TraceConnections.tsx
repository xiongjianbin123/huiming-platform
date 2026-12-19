import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { manufacturingApi } from '../../api/manufacturing'
import type { MaterialLotDetail, OrderDetail, UnitDetail } from '../../api/manufacturing'
import RecordDialog from './RecordDialog'
import {useOrderDirectory} from './useOrderDirectory'
import OrderDirectoryPager from './OrderDirectoryPager'
import {createLatestReader} from './latestReader'
import {materialLinkCheck} from './materialLinkCheck'
import LotSelector from './LotSelector'
import { quantityText, submissionError, useSubmission, todayLocal } from './recordUtils'

export default function TraceConnections({ detail, onChange }: { detail: UnitDetail; onChange: (updated: UnitDetail) => void }) {
  const [modal, setModal] = useState<'order' | 'material' | null>(null)
  const [query, setQuery] = useState('')
  const [draftQuery, setDraftQuery] = useState('')
  const [offset, setOffset] = useState(0)
  const [listRefresh, setListRefresh] = useState(0)
  const directory = useOrderDirectory(query, offset, listRefresh, modal === 'order')
  const orders = directory?.data?.items || []
  const [material, setMaterial] = useState<MaterialLotDetail | null>(null)
  const [occurredOn, setOccurredOn] = useState(todayLocal)
  const materialCheck = materialLinkCheck(material, occurredOn, todayLocal())
  const [order, setOrder] = useState<OrderDetail | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [orderReader] = useState(() => createLatestReader<OrderDetail>())
  useEffect(() => () => orderReader.cancel(), [orderReader])
  const submit = useSubmission()
  const changeCandidates = (q: string, page: number) => {
    orderReader.cancel(); setOrder(null); setError(''); setQuery(q); setOffset(page); setListRefresh(v => v + 1)
  }
  const selectOrder = async (id: string) => {
    orderReader.cancel(); setOrder(null); setError('')
    if (!id) return
    await orderReader.read(() => manufacturingApi.order(Number(id)).then(r => r.data), state => {
      if (state.status === 'ready') setOrder(state.value)
      else if (state.status === 'error') setError('订单读取失败，请重新选择。')
    })
  }
  const save = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault(); if (modal === 'material' && materialCheck.blocked) {setError(materialCheck.reasons.join(' ')); return} setError(''); setBusy(true)
    const fields = new FormData(event.currentTarget)
    try {
      if (modal === 'order' && order?.mapping) onChange((await manufacturingApi.linkOrder(detail.id, submit({ revision: detail.revision, order_id: order.id, source_fingerprint: order.fingerprint, mapping_id: order.mapping.id, evidence: String(fields.get('evidence')) }))).data)
      if (modal === 'material') onChange((await manufacturingApi.linkMaterial(detail.id, submit({ revision: detail.revision, lot_id: Number(fields.get('lot_id')), quantity: String(fields.get('quantity')), occurred_on: String(fields.get('occurred_on')), evidence: String(fields.get('evidence')) }))).data)
      setModal(null)
    } catch (cause) { setError(submissionError(cause, '关联保存失败，请重试。')) } finally { setBusy(false) }
  }
  const latest = detail.order_links.at(-1)
  return <section className="mf-connections"><header><h3>订单与物料关联</h3><div><Link className="mf-text" to={`/manufacturing?section=genealogy&node_kind=unit&node=${encodeURIComponent(detail.id)}`}>查看装配谱系</Link><button className="mf-text" onClick={() => { changeCandidates('', 0); setDraftQuery(''); setModal('order') }}>关联 ERP 订单</button><button className="mf-text" onClick={() => { setMaterial(null); setOccurredOn(todayLocal()); setError(''); setModal('material') }}>关联物料批次</button></div></header>
    {latest ? <div className="mf-order-attachment"><Link to={`/manufacturing?section=orders&order=${latest.erp_order_id}`}>{latest.snapshot.order_no || `ERP 订单 #${latest.erp_order_id}`} / {latest.snapshot.product_code}</Link><small>关联时的订单快照 / 对应修订 #{latest.mapping_id}</small><p>{latest.evidence}</p></div> : <p className="mf-muted">尚未关联 ERP 订单；人工录入订单编号单独保留为备注。</p>}
    {detail.order_links.length > 1 && <details><summary>查看全部订单关联历史</summary>{detail.order_links.map(link => <p key={link.id}>{link.snapshot.order_no || `订单#${link.erp_order_id}`} / 修订 #{link.mapping_id}<br />{link.actor} / {new Date(link.created_at).toLocaleString('zh-CN')}<br />{link.evidence}</p>)}</details>}
    <div className="mf-linked-materials">{detail.material_links.map(link => <article key={link.id}><Link to={`/manufacturing?section=materials&lot=${link.lot_id}`}>{link.source_snapshot.name} / {link.source_snapshot.code}</Link><p>{link.supplier} / 批次 {link.supplier_lot}</p><small>{quantityText(link.quantity)} {link.unit} / 装配发生于 {link.occurred_on}</small><p>{link.evidence}</p></article>)}</div>{!detail.material_links.length && <p className="mf-muted">尚无物料批次装配关联。</p>}
    {modal && <RecordDialog title={modal === 'order' ? '关联 ERP 订单' : '关联物料批次'} busy={busy} onClose={() => { orderReader.cancel(); setModal(null) }}><form onSubmit={save}><p>产品序列号 {detail.id} / {detail.product_id}</p>{error && <p role="alert" className="mf-source-warning">{error}</p>}{modal === 'order' ? <><div className="od-query"><label>查找ERP订单<input value={draftQuery} maxLength={100} disabled={busy} placeholder="订单号、产品编码或名称" onChange={event => setDraftQuery(event.target.value)} onKeyDown={event => {if (event.key === 'Enter') {event.preventDefault(); changeCandidates(draftQuery.trim(), 0)}}} /></label><button type="button" disabled={busy} onClick={() => changeCandidates(draftQuery.trim(), 0)}>查找订单</button></div>{!directory && <p role="status">正在读取候选订单…</p>}{directory?.error && <p role="alert">{directory.error}<button type="button" onClick={() => changeCandidates(query, offset)}>重读候选订单</button></p>}<label>ERP 订单<select required disabled={busy || !directory?.data} value={order?.id || ''} onChange={event => void selectOrder(event.target.value)}><option value="">选择原始生产订单</option>{orders.map(item => <option key={item.id} value={item.id}>{item.order_no || `记录#${item.id}`} / {item.product_code} / {item.product_name}</option>)}</select></label>{directory?.data && <OrderDirectoryPager offset={offset} total={directory.data.total} count={orders.length} hasMore={directory.data.has_more} busy={busy} onPage={page => changeCandidates(query, page)} />}{directory?.data && !orders.length && <p>当前条件没有候选订单，请调整查找条件。</p>}{order && <div className="mf-care-review"><p>{order.product_code} / {order.model || '型号未提供'}<br />计划数量 {quantityText(order.quantity)}</p>{order.mapping ? <p>已确认对应：{order.mapping.product_id}<br />{order.mapping.evidence}</p> : <p>请先在订单页面确认产品对应关系。</p>}{order.mapping && order.mapping.product_id !== detail.product_id && <p className="mf-source-warning">本订单对应型号与当前产品档案不一致，无法关联。</p>}</div>}</> : <><LotSelector busy={busy} onSelect={setMaterial} /><div className="mf-form-grid"><label>本次装配用量<input name="quantity" type="number" step="any" min="0.000001" required /></label><label>装配发生日期<input name="occurred_on" type="date" max={todayLocal()} value={occurredOn} onChange={event => setOccurredOn(event.target.value)} required /></label></div>{material && <section className="mf-care-review" aria-label="所选物料批次核对"><strong>{material.source_snapshot.code} / {material.supplier_lot}</strong><p>供应商：{material.supplier}<br />有效期结束：{material.expires_on || '未登记'}<br />批次登记数量：{quantityText(material.received_quantity)} {material.unit}<br />累计已关联数量：{quantityText(material.linked_quantity)} {material.unit}</p>{materialCheck.reasons.map(reason=><p key={reason} className="mf-source-warning">{reason}</p>)}{materialCheck.notes.map(note=><p key={note} className="mf-muted">{note}</p>)}{materialCheck.holdIds.map(id=><p key={id}><Link to={`/manufacturing?section=holds&hold=${id}`}>查看隔离记录 #{id}</Link></p>)}<Link to={`/manufacturing?section=materials&lot=${material.id}`}>查看原批次档案</Link></section>}<p className="mf-muted">保存时将再次核对有效期、隔离、累计用量及产品版本。这里只登记实际装配关联；库存领用与扣库在原系统办理。</p></>}<label>实际关联依据<textarea name="evidence" rows={3} minLength={4} maxLength={4000} required placeholder="核对订单、序列号或实际物料标签的依据" /></label><button className="mf-primary" disabled={busy || (modal === 'material' && materialCheck.blocked) || (modal === 'order' && (!order?.mapping || order.mapping.product_id !== detail.product_id))}>{busy ? '保存中…' : '保存关联'}</button></form></RecordDialog>}
  </section>
}
