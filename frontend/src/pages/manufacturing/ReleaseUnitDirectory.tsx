import {useState} from 'react'
import {useSearchParams} from 'react-router-dom'
import {useObjectDirectory} from './useObjectDirectory'
import ObjectDirectoryPager from './ObjectDirectoryPager'

export default function ReleaseUnitDirectory({selected,busy,onSelect}:{selected:string;busy:boolean;onSelect:(id:string)=>void}){
 const [params,setParams]=useSearchParams(),q=params.get('release_unit_q')||'',raw=params.get('release_unit_offset')||'0',offset=/^\d+$/.test(raw)?Number(raw):-1
 const [refresh,setRefresh]=useState(0)
 const page=useObjectDirectory({q,kind:'unit',offset,refresh})
 const navigate=(query:string,next:number)=>{const updated=new URLSearchParams(params);updated.set('release_unit_q',query);updated.set('release_unit_offset',String(next));setParams(updated);setRefresh(v=>v+1)}
 return <section aria-label="待放行产品目录" className="mf-release-unit-directory">
  <form className="od-query" onSubmit={e=>{e.preventDefault();navigate(String(new FormData(e.currentTarget).get('unit_query')||'').trim(),0)}}><label>查询已登记产品<input key={q} name="unit_query" defaultValue={q} maxLength={100} disabled={busy} placeholder="序列号、产品型号、批次或订单备注"/></label><button disabled={busy}>查询产品</button></form>
  {!page&&<p role="status">正在读取产品目录…</p>}{page?.error&&<p role="alert">{page.error}<button type="button" disabled={busy} onClick={()=>setRefresh(v=>v+1)}>重读产品目录</button></p>}
  {page?.data&&<><p>符合条件的已登记产品 {page.data.total} 台</p>{page.data.items.map(u=><button type="button" disabled={busy} key={u.id} aria-pressed={selected===u.id} className={selected===u.id?'selected':''} onClick={()=>onSelect(u.id)}><strong>{u.id}</strong><small>{u.part_no} / {u.lot}</small>{!!u.material_holds?.length&&<span>物料隔离待核查</span>}</button>)}{!page.data.items.length&&<p>没有符合条件的产品，请核对标签或调整查询。</p>}<ObjectDirectoryPager offset={offset} total={page.data.total} count={page.data.items.length} hasMore={page.data.has_more} busy={busy} onPage={next=>navigate(q,next)}/></>}
 </section>
}
