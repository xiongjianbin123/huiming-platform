import {useRef} from 'react'
import {Link,useSearchParams} from 'react-router-dom'
import type {Catalog} from '../../api/manufacturing'
import {processAtlas,atlasEquipment} from './atlasRelations'
import './ProcessAtlas.css'

export default function ProcessAtlas({catalog}:{catalog:Catalog}) {
  const [params,setParams]=useSearchParams()
  const detail=useRef<HTMLDivElement>(null),directory=useRef<HTMLElement>(null)
  const showDetail=()=>{if(window.matchMedia('(max-width:1100px)').matches)requestAnimationFrame(()=>{detail.current?.focus({preventScroll:true});detail.current?.scrollIntoView({block:'start'})})}
  const groups=processAtlas(catalog),selected=params.get('atlas_process')||groups[0]?.id||'unassigned'
  const group=groups.find(g=>g.id===selected),query=params.get('atlas_q')||''
  const raw=Number(params.get('atlas_page')||0),page=Number.isSafeInteger(raw)&&raw>=0?raw:0
  const filtered=group?atlasEquipment(group,query,catalog):[],rows=filtered.slice(page*8,page*8+8)
  const zoneName=(id:string)=>catalog.zones.find(z=>z.id===id)?.name||`区域待核查（${id}）`
  const update=(fields:Record<string,string>)=>setParams(previous=>{const next=new URLSearchParams(previous);for(const [k,v]of Object.entries(fields)){if(v)next.set(k,v);else next.delete(k)}return next},{replace:true})
  const unassigned=groups.find(g=>g.id==='unassigned')!
  return <section className="mf-atlas" aria-label="工序与设备全景">
    <header className="mf-atlas-header"><div><h2>工序与设备全景</h2><p>从一处工序，展开设备、空间与作业依据。</p></div><dl><div><dt>工序目录</dt><dd>{catalog.processes.length}<small>项</small></dd></div><div><dt>已关联设备</dt><dd>{catalog.equipment.length-unassigned.equipment.length}<small>项</small></dd></div><div><dt>关联待补充</dt><dd>{unassigned.equipment.length}<small>项</small></dd></div></dl></header>
    <div className="mf-atlas-layout"><nav className="mf-atlas-directory" ref={directory} aria-label="选择全景工序">{groups.map(g=><button key={g.id} aria-pressed={selected===g.id} className={g.process?'':'mf-atlas-unassigned'} onClick={()=>{update({atlas_process:g.id,atlas_q:'',atlas_page:''});showDetail()}}><span>{g.process?.id||'设备归集'}</span><strong>{g.process?.name||'未关联工序'}</strong><footer><span>{g.equipment.length} 项设备</span><i aria-hidden="true"/></footer></button>)}</nav>
      <div className="mf-atlas-detail" ref={detail} tabIndex={-1} aria-live="polite">{group?<>
        <button className="mf-atlas-back" onClick={()=>{directory.current?.scrollIntoView({block:'start'});directory.current?.querySelector<HTMLButtonElement>('button[aria-pressed=true]')?.focus({preventScroll:true})}}>返回工序选择</button>
        <header><span>{group.process?.id||'关联待补充'}</span><h3>{group.process?.name||'未关联工序的设备'}</h3><p>{group.process?.station||'保留原台账设备，工序关系待确认。'}</p></header>
        <div className="mf-atlas-mix"><span>生产设备 <b>{group.production}</b></span><span>检验设备 <b>{group.inspection}</b></span><span>关联区域 <b>{group.zones.length}</b></span></div>
        {group.process&&<div className="mf-atlas-shortcuts"><Link to={`/manufacturing?section=processes&process=${encodeURIComponent(group.id)}`}>查看待执行档案</Link><Link to={`/manufacturing?section=engineering&process=${encodeURIComponent(group.id)}`}>查看作业依据</Link></div>}
        <form className="mf-atlas-search" onSubmit={e=>{e.preventDefault();update({atlas_q:String(new FormData(e.currentTarget).get('atlas_q')||'').trim(),atlas_page:''})}}><input key={selected+query} name="atlas_q" defaultValue={query} maxLength={100} aria-label="查找当前工序设备" placeholder="按设备编号、名称或区域查找"/><button>查找设备</button></form>
        <div className="mf-atlas-equipment" aria-label="当前工序设备">{rows.map(e=><Link key={e.id} to={`/manufacturing?section=equipment&equipment=${encodeURIComponent(e.id)}`}><div><small>{e.id}</small><strong>{e.name}</strong><span>{zoneName(e.zoneId)}</span></div><span className="mf-atlas-category">{e.category==='inspection'?'检验':e.category==='production'?'生产':'类别待核查'}</span></Link>)}</div>
        {!rows.length&&<div className="mf-atlas-empty"><strong>{page?'当前页没有设备':query?'没有匹配设备':'暂无明确关联设备'}</strong><p>{group.equipment.length?'调整关键词或回到第一页查看。':'目录仍保留此工序，可进入工作台核查作业依据。'}</p>{(query||page>0)&&<button onClick={()=>update({atlas_q:'',atlas_page:''})}>查看本组全部设备</button>}</div>}
        {(filtered.length>8||page>0)&&<nav className="mf-atlas-pagination" aria-label="全景设备分页"><button disabled={page===0} onClick={()=>{update({atlas_page:String(page-1)});showDetail()}}>上一页设备</button><span>{rows.length?page*8+1:0}–{rows.length?page*8+rows.length:0} / {filtered.length}</span><button disabled={(page+1)*8>=filtered.length} onClick={()=>{update({atlas_page:String(page+1)});showDetail()}}>下一页设备</button></nav>}
      </>:<div className="mf-atlas-empty"><h3>此工序不在当前基地目录</h3><p>从左侧选择一个工序重新查看。</p></div>}</div>
    </div><footer className="mf-atlas-basis">按三维基地目录的明确编号关联；目录顺序不代表某一型号的批准生产路线，设备数量不代表在线数量。</footer>
  </section>
}
