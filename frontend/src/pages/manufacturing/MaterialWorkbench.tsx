import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { manufacturingApi } from '../../api/manufacturing'
import type { MaterialLotDetail } from '../../api/manufacturing'
import MaterialLotDialog from './MaterialLotDialog'
import {useLotDirectory} from './useLotDirectory'
import LotDirectoryPager from './LotDirectoryPager'
import { quantityText, todayLocal } from './recordUtils'
import { materialSourceLocation } from './materialSourceSelection'


export default function MaterialWorkbench({ onOpenUnit }: { onOpenUnit: (serial: string) => void }) {
  const [params, setParams] = useSearchParams()
  const selected = params.get('lot')
  const validSelected = !!selected && /^\d+$/.test(selected) && Number.isSafeInteger(Number(selected)) && Number(selected) > 0
  const query = params.get('lot_q') || ''
  const rawOffset = params.get('lot_offset') || '0'
  const offset = /^\d+$/.test(rawOffset) ? Number(rawOffset) : -1
  const [refresh,setRefresh] = useState(0)
  const directory=useLotDirectory(query,offset,refresh)
  const updateDirectory=(q:string,page:number)=>{setParams(previous=>{const next=new URLSearchParams(previous);if(q)next.set('lot_q',q);else next.delete('lot_q');if(page)next.set('lot_offset',String(page));else next.delete('lot_offset');return next});if(q===query&&page===offset)setRefresh(value=>value+1)}
  const [create, setCreate] = useState(false)
  const detailKey = JSON.stringify([selected,refresh])
  const [detailRead,setDetailRead] = useState<{key:string;data?:MaterialLotDetail;error?:string}|null>(null)
  const detail = detailRead?.key === detailKey ? detailRead.data || null : null
  const error = selected && !validSelected ? '物料批次编号无效，请从目录选择原记录。' : detailRead?.key === detailKey ? detailRead.error || '' : ''
  const load = () => { setRefresh(value=>value+1) }
  useEffect(() => {
    if (!validSelected) return
    let current = true
    manufacturingApi.lot(Number(selected)).then(response => { if (current) setDetailRead({key:detailKey,data:response.data}) }).catch(() => { if (current) setDetailRead({key:detailKey,error:'无法读取该物料批次，请核查原记录后重新读取。'}) })
    return () => { current = false }
  }, [selected,refresh,detailKey,validSelected])
  const matches = directory?.data?.items || []
  return <>
    <div className="mf-reference-note"><strong>物料批次与产品谱系</strong><p>按实际供应商标签登记批次，建立物料到产品的关联，可反查受影响序列号。此处保存装配追溯记录，ERP/WMS 扣库仍在原系统办理。</p></div>
    {error && <div className="mf-error" role="alert">{error} {validSelected ? <button onClick={load}>重新读取</button> : <button onClick={() => setParams(previous => {const next=new URLSearchParams(previous);next.delete('lot');return next})}>返回批次目录</button>}</div>}
    <form className="mf-toolbar" onSubmit={event=>{event.preventDefault();updateDirectory(String(new FormData(event.currentTarget).get('lot_q')||'').trim(),0)}}><label><input key={query} name="lot_q" aria-label="查找物料目录" defaultValue={query} maxLength={100} placeholder="物料编码、名称、供应商或批次" onKeyDown={event=>{if(event.key==='Enter'){event.preventDefault();updateDirectory(event.currentTarget.value.trim(),0)}}} /></label><button type="submit" className="mf-text">查询批次</button><span className="mf-muted">{directory?.data ? `匹配 ${directory.data.total} 个批次 / 每页 25 条` : '正在核对目录'}</span><button type="button" className="mf-primary" onClick={() => { setCreate(true) }}>登记物料批次</button></form>
    {!directory&&<p role="status">正在读取物料目录…</p>}{directory?.error&&<p role="alert" className="mf-source-warning">{directory.error}<button onClick={load}>重新读取批次目录</button></p>}{directory?.data&&<LotDirectoryPager offset={offset} total={directory.data.total} count={matches.length} hasMore={directory.data.has_more} onPage={page=>updateDirectory(query,page)}/>}
    <div className={'mf-object-layout mf-material-layout'+(selected ? ' is-selected' : '')}><section className="mf-panel mf-table-wrap"><table className="mf-table"><thead><tr><th>物料 / 来源</th><th>供应商批次</th><th>有效期</th><th>查看</th></tr></thead><tbody>{matches.map(lot => <tr key={lot.id} className={String(lot.id) === selected ? 'selected' : ''}><td>{lot.source_snapshot.name}<small>{lot.source_snapshot.code} / {lot.source.toUpperCase()} #{lot.source_id}</small></td><td>{lot.supplier_lot}<small>{lot.supplier}</small>{!lot.source_readable&&<small className="mf-source-warning">原物料依据待核查，不能作为候选直接关联</small>}{!!lot.active_hold_id && <Link className="mf-source-warning" to={`/manufacturing?section=holds&hold=${lot.active_hold_id}`}>隔离待核查</Link>}</td><td>{lot.expires_on || '未提供'}{lot.expires_on && lot.expires_on < todayLocal() && <small className="mf-source-warning">已过期</small>}</td><td><button className="mf-text" onClick={() => setParams(previous=>{const next=new URLSearchParams(previous);next.set('lot',String(lot.id));return next})}>查看谱系</button></td></tr>)}</tbody></table>{directory?.data && !matches.length && <div className="mf-empty"><h3>尚无匹配批次</h3><p>库存台账没有供应商批次字段时，需要按实际来料标签登记。</p></div>}</section>
    <aside className="mf-detail-panel">{detail ? <><span className="mf-detail-kicker">平台批次记录 #{detail.id}</span><h2>{detail.source_snapshot.name}</h2><p>{detail.source_snapshot.code} / {detail.source.toUpperCase()} #{detail.source_id}</p><dl><div><dt>原登记物料位置</dt><dd>{materialSourceLocation(detail.source_snapshot)}</dd></div><div><dt>供应商 / 批次</dt><dd>{detail.supplier}<br />{detail.supplier_lot}</dd></div><div><dt>批次数量 / 已关联数量</dt><dd>{quantityText(detail.received_quantity)} / {quantityText(detail.linked_quantity)} {detail.unit}</dd></div><div><dt>有效期结束</dt><dd>{detail.expires_on || '未提供'}</dd></div></dl>{detail.expires_on && detail.expires_on < todayLocal() && <p className="mf-source-warning">该批次已过期。装配发生日期不得晚于有效期结束。</p>}<p>{detail.evidence}</p><small className="mf-muted">{detail.actor} / {new Date(detail.created_at).toLocaleString('zh-CN')}</small><div className="mf-lot-holds"><h3>物料隔离记录</h3>{detail.holds?.map(hold => <Link key={hold.id} to={`/manufacturing?section=holds&hold=${hold.id}`} className={hold.status !== 'closed' ? 'mf-source-warning' : ''}>#{hold.id} {hold.title}<small>{hold.status === 'closed' ? '已解除平台隔离' : '隔离中，暂缓新的用料登记'}</small></Link>)}{!detail.holds?.some(hold => hold.status !== 'closed') && <Link className="mf-text" to={`/manufacturing?section=holds&new=1&lot=${detail.id}`}>登记物料隔离</Link>}</div><p><Link to={`/manufacturing?section=handling&handling_lot=${detail.id}`}>查看该批次的逐包装处理履历</Link></p><h3>关联产品档案</h3><div className="mf-material-descendants">{detail.links.map(link => <button key={link.id} onClick={() => onOpenUnit(link.unit_id)}><strong>{link.unit_id}</strong><span>{link.quantity} {detail.unit} / {link.occurred_on}</span><small>{link.product_id} / {link.status === 'held' ? '待处置' : '查看历史'}</small></button>)}</div>{detail.board_links?.map(link => <Link className="mf-board-link" key={link.id} to={`/manufacturing?section=genealogy&node_kind=board&node=${encodeURIComponent(link.board_id)}`}><strong>板件 {link.board_id}</strong><small>{quantityText(link.quantity)} {detail.unit} / {link.occurred_on}</small><small>查看板件与整机去向</small></Link>)}{!detail.links.length && !detail.board_links?.length && <p className="mf-muted">尚无产品或板件装配关联。</p>}</> : <div className="mf-empty"><h3>{error ? '物料批次待核查' : selected ? '正在读取物料批次…' : '选择物料批次'}</h3><p>{error ? '原始依据未读出，重新读取成功后才能查看详情。' : '查看供应商批次、数量与产品去向。'}</p></div>}</aside></div>
    {create && <MaterialLotDialog onClose={() => setCreate(false)} onSaved={id => {setCreate(false); setParams(previous => {const next=new URLSearchParams(previous); next.set('section','materials'); next.set('lot',String(id)); return next}); load()}} />}
  </>
}
