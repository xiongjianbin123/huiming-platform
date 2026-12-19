import {useEffect,useState} from 'react'
import {manufacturingApi} from '../../api/manufacturing'
import type {MaterialLotDetail} from '../../api/manufacturing'
import {createLatestReader} from './latestReader'
import {useLotDirectory} from './useLotDirectory'
import LotDirectoryPager from './LotDirectoryPager'

export default function LotSelector({initialId='',busy=false,onSelect}:{initialId?:string;busy?:boolean;onSelect?:(lot:MaterialLotDetail|null)=>void}){
 const [q,setQ]=useState(''),[draft,setDraft]=useState(''),[offset,setOffset]=useState(0),[refresh,setRefresh]=useState(0)
 const page=useLotDirectory(q,offset,refresh)
 const [selected,setSelected]=useState<MaterialLotDetail|null>(null),[error,setError]=useState(''),[loading,setLoading]=useState(false)
 const [reader]=useState(()=>createLatestReader<MaterialLotDetail>())
 useEffect(()=>{
  if(initialId&&/^\d+$/.test(initialId))void reader.read(()=>manufacturingApi.lot(Number(initialId)).then(r=>r.data),s=>{
   setLoading(s.status==='loading');if(s.status==='ready'){setSelected(s.value);onSelect?.(s.value)}else if(s.status==='error')setError('原链接批次无法读取，请重新查找。')
  })
  return()=>reader.cancel()
 },[initialId,onSelect,reader])
 const clear=()=>{reader.cancel();setSelected(null);onSelect?.(null);setError('');setLoading(false)}
 const choose=(id:string)=>{clear();if(id)void reader.read(()=>manufacturingApi.lot(Number(id)).then(r=>r.data),s=>{setLoading(s.status==='loading');if(s.status==='ready'){setSelected(s.value);onSelect?.(s.value)}else if(s.status==='error')setError('物料批次详情无法读取，请重新选择。')})}
 const search=()=>{clear();setQ(draft.trim());setOffset(0);setRefresh(v=>v+1)}
 return <div>
  <div className="od-query"><label>查找物料批次<input disabled={busy} maxLength={100} value={draft} onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();search()}}} placeholder="物料编码、名称、供应商或批次"/></label><button type="button" disabled={busy} onClick={search}>查找批次</button></div>
  {!page&&<p role="status">正在读取批次目录…</p>}{page?.error&&<p role="alert">{page.error}<button type="button" disabled={busy} onClick={()=>{clear();setRefresh(v=>v+1)}}>重读批次目录</button></p>}
  <label>实际物料批次<select name="lot_id" required disabled={busy} value={selected?.id||''} onChange={e=>choose(e.target.value)}><option value="">选择已登记供应商批次</option>{selected&&!page?.data?.items.some(l=>l.id===selected.id)&&<option value={selected.id}>{selected.source_snapshot.code} / {selected.supplier_lot} / 原链接批次</option>}{page?.data?.items.map(l=><option key={l.id} value={l.id} disabled={!l.source_readable}>{l.source_snapshot.code||`记录#${l.id}`} / {l.source_snapshot.name} / {l.supplier_lot} / {l.unit}{!l.source_readable?' / 原依据待核查':''}</option>)}</select></label>
  {loading&&<p role="status">正在核对所选批次…</p>}{error&&<p role="alert" className="mf-source-warning">{error}</p>}
  {page?.data&&<><LotDirectoryPager offset={offset} total={page.data.total} count={page.data.items.length} hasMore={page.data.has_more} busy={busy} onPage={next=>{clear();setOffset(next)}}/>{!page.data.items.length&&<p>当前条件没有批次，请调整查询。</p>}</>}
 </div>
}
