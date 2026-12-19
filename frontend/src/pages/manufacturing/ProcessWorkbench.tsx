import {useEffect, useState} from 'react'
import {Link, useSearchParams} from 'react-router-dom'
import client from '../../api/client'
import type {Catalog, FactoryProcess} from '../../api/manufacturing'
import './ProcessWorkbench.css'

type Process = FactoryProcess & {equipment_ids: string[]; pending_count: number; held_count: number; retired_count: number}
type PendingUnit = {serial: string; product_id: string; lot: string; step_id: string; step_name: string; equipment_ids: string[]; version_id: number; version_label: string; version_status: string; unit_status: string; completed_steps: number; total_steps: number}
type Board = {items: Process[]; selected: Process | null; units: PendingUnit[]; total: number; offset: number; has_more: boolean; scope: Record<string, number>; checked_at: string; basis: string}

export default function ProcessWorkbench({catalog, directoryQuery}: {catalog: Catalog; directoryQuery: string}) {
  const [params,setParams] = useSearchParams()
  const process = params.get('process') || '', q = params.get('process_q') || ''
  const raw = params.get('process_offset') || '0', offset = /^\d+$/.test(raw) ? Number(raw) : -1
  const [refresh,setRefresh] = useState(0)
  const key = JSON.stringify([process,q,offset,refresh])
  const [result,setResult] = useState<{key:string; data?:Board; error?:string} | null>(null)
  const current = result?.key === key ? result : null, data = current?.data
  const update = (fields:Record<string,string>) => setParams(previous => {const next=new URLSearchParams(previous);for(const [k,v] of Object.entries(fields)){if(v)next.set(k,v);else next.delete(k)}return next})
  useEffect(() => {
    if(document.hidden)return
    let active=true
    client.get<Board>('/api/manufacturing/process-board',{params:{process,q,offset}}).then(r=>{if(active)setResult({key,data:r.data})}).catch(()=>{if(active)setResult({key,error:'工序清单暂不可读取，请核对所选工序并重新读取。'})})
    return()=>{active=false}
  },[process,q,offset,key])
  useEffect(()=>{const reread=()=>setRefresh(v=>v+1);const timer=setInterval(()=>{if(!document.hidden)reread()},30000);document.addEventListener('visibilitychange',reread);return()=>{clearInterval(timer);document.removeEventListener('visibilitychange',reread)}},[])
  return <div className="pw-workbench">
    <header className="pw-intro"><div><small>PROCESS / 工序执行</small><h2>沿原工艺，找到下一步。</h2><p>设备沿用基地目录编号，产品按冻结路线的下一节点归集。</p></div><button onClick={()=>setRefresh(v=>v+1)}>重新读取工序</button></header>
    {current?.error && <p role="alert" className="mf-source-warning">{current.error} <button onClick={()=>update({process:'',process_offset:''})}>返回工序目录</button></p>}
    {!current && <p role="status">正在核对单件工艺与工序…</p>}
    {data && <>
      <div className="pw-scope"><span>已登记档案 <b>{data.scope.total}</b></span><span>下一节点已指定工序 <b>{data.scope.assigned_next_process}</b></span><span>未关联路线 <b>{data.scope.without_route}</b></span><span>下一节点未指定工序 <b>{data.scope.without_process}</b></span><span>路线节点记录完成 <b>{data.scope.completed_route}</b></span><span>原记录待核查 <b>{data.scope.unreadable}</b></span></div>
      {!!data.scope.unreadable && <p className="mf-source-warning">部分原工艺无法完整读取，待执行数量不包含这些档案，不能视为现场完整在制数量。</p>}
      <div className="pw-layout"><nav className="pw-directory" aria-label="工序目录">{data.items.filter(p=>[p.id,p.name,p.station].join(' ').toLocaleLowerCase().includes(directoryQuery.toLocaleLowerCase())).map(p=><button key={p.id} aria-pressed={process===p.id} onClick={()=>update({process:p.id,process_q:'',process_offset:''})}><small>{p.id} · {p.station}</small><strong>{p.name}</strong><span>下一节点待执行 <b>{p.pending_count}</b> · 目录设备 {p.equipment_ids.length}</span>{!!(p.held_count+p.retired_count)&&<em>有待处置档案或非现行版本</em>}</button>)}{!data.items.some(p=>[p.id,p.name,p.station].join(' ').toLocaleLowerCase().includes(directoryQuery.toLocaleLowerCase()))&&<p className="pw-empty">没有匹配工序，请调整上方搜索。</p>}</nav>
      <section className="pw-detail">{data.selected ? <>
        <header><small>{data.selected.id}</small><h2>{data.selected.name}</h2><p>{data.selected.station}{data.selected.note && ` / ${data.selected.note}`}</p><Link to={`/manufacturing?section=engineering&process=${encodeURIComponent(process)}`}>查看作业依据</Link></header>
        <h3>目录关联设备</h3><div className="pw-equipment">{data.selected.equipment_ids.map(id=><Link key={id} to={`/manufacturing?section=equipment&equipment=${id}`}>{catalog.equipment.find(e=>e.id===id)?.name || id}<small>{id}</small></Link>)}{!data.selected.equipment_ids.length&&<p>目录尚无明确设备关联。</p>}</div>
        <h3>下一节点待执行档案</h3><p className="pw-note">依据已登记节点列出待执行项；不表示产品已到达现场工位，也不代表允许立即开工。</p>
        <form className="pw-search" onSubmit={e=>{e.preventDefault();update({process_q:String(new FormData(e.currentTarget).get('q')||'').trim(),process_offset:''})}}><input key={q} name="q" aria-label="查找工序关联档案" maxLength={100} defaultValue={q} placeholder="序列号、产品型号或批次"/><button>查找档案</button></form>
        {!data.units.length&&<p className="pw-empty">当前范围没有下一节点待执行档案。未关联路线或未指定工序的记录，需先到产品追溯核对。</p>}
        {data.units.map(u=><article className="pw-unit" key={u.serial}><div><Link to={`/manufacturing?section=trace&serial=${encodeURIComponent(u.serial)}`}><strong>{u.serial}</strong></Link><p>{u.product_id} / {u.lot}</p></div><p>{u.step_name} · 已记录 {u.completed_steps}/{u.total_steps} 节点</p><Link to={`/manufacturing?section=routes&version=${u.version_id}`}>工艺 {u.version_label}</Link><div className="pw-node-equipment">{u.equipment_ids.map(id=><Link key={id} to={`/manufacturing?section=equipment&equipment=${id}`}>{id}</Link>)}</div>{u.unit_status==='held'&&<p className="mf-source-warning">原档案待处置，请先核查质量与隔离依据。</p>}{u.version_status!=='reviewed'&&<p className="mf-source-warning">原工艺版本非现行核验状态，请先核对变更。</p>}<Link to={`/manufacturing?section=timeline&timeline_serial=${encodeURIComponent(u.serial)}`}>查看全过程记录</Link></article>)}
        <nav className="pw-pagination" aria-label="工序档案分页"><button disabled={offset<=0} onClick={()=>update({process_offset:String(Math.max(0,offset-25))})}>上一页档案</button><span>{data.units.length?offset+1:0}–{data.units.length?offset+data.units.length:0} / {data.total}</span><button disabled={!data.has_more} onClick={()=>update({process_offset:String(offset+25)})}>下一页档案</button></nav>
      </> : <div className="pw-empty"><h3>选择工序，查看设备与待执行档案</h3><p>沿工序目录进入原设备、作业依据与单件记录。</p></div>}</section></div>
      <details className="pw-basis"><summary>归集范围与读取时间</summary><p>{data.basis}</p><p>读取于 {new Date(data.checked_at).toLocaleString('zh-CN',{hour12:false})}；页面可见时每30秒重读。</p></details>
    </>}
  </div>
}
