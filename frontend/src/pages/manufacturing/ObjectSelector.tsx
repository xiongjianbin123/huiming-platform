import {useState} from 'react'
import type {GenealogyNode} from '../../api/manufacturing'
import {useObjectDirectory} from './useObjectDirectory'
import ObjectDirectoryPager from './ObjectDirectoryPager'
const names={board:'板件',unit:'整机',package:'包装'}
const key=(item:GenealogyNode)=>item.kind+':'+item.id

export default function ObjectSelector({parent,busy,onSelect}:{parent:GenealogyNode;busy:boolean;onSelect:(item:GenealogyNode|null)=>void}){
 const [draft,setDraft]=useState(''),[q,setQ]=useState(''),[offset,setOffset]=useState(0),[refresh,setRefresh]=useState(0),[selected,setSelected]=useState('')
 const page=useObjectDirectory({q,offset,refresh,parentKind:parent.kind,parentId:parent.id})
 const clear=()=>{setSelected('');onSelect(null)}
 const search=()=>{clear();setQ(draft.trim());setOffset(0);setRefresh(v=>v+1)}
 return <div>
  <div className="od-query"><label>查询装入对象<input disabled={busy} maxLength={100} value={draft} onChange={e=>setDraft(e.target.value)} placeholder="实际板号、整机序列号或内包装号" onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();search()}}}/></label><button type="button" disabled={busy} onClick={search}>查询装入对象</button></div>
  {!page&&<p role="status">正在读取装配候选…</p>}{page?.error&&<p role="alert">{page.error}<button type="button" disabled={busy} onClick={search}>重读装配候选</button></p>}
  <label>实际装入对象<select name="child" required disabled={busy} value={selected} onChange={e=>{const item=page?.data?.items.find(i=>key(i)===e.target.value);setSelected(item?key(item):'');onSelect(item||null)}}><option value="">按实际标签选择</option>{page?.data?.items.map(item=><option key={key(item)} value={key(item)}>{names[item.kind]} / {item.id} / {item.name}{item.material_holds?.length?' / 隔离待核查':''}</option>)}</select></label>
  {page?.data&&<><ObjectDirectoryPager offset={offset} total={page.data.total} count={page.data.items.length} hasMore={page.data.has_more} busy={busy} onPage={next=>{clear();setOffset(next)}}/>{!page.data.items.length&&<p>当前条件没有该层级的对象，请核对标签或调整查询。</p>}</>}
  <p className="mf-muted">整机选择板件，包装选择整机或内包装。保存时再次核对对象版本、隔离和装拆时序。</p>
 </div>
}
