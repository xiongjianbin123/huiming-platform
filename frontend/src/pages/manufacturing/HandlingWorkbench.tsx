import { useCallback, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { getUser } from '../../api/wmsAuthStorage'
import type { Catalog, MaterialLotDetail } from '../../api/manufacturing'
import { handlingApi, handlingOperations } from './handlingApi'
import type { HandlingPackage, HandlingRecord } from './handlingApi'
import { createLatestReader } from './latestReader'
import type { ReadState } from './latestReader'
import { materialSourceNeedsReload } from './materialSourceSelection'
import { quantityText, submissionError, useSubmission } from './recordUtils'
import RecordDialog from './RecordDialog'
import LotSelector from './LotSelector'
import './HandlingWorkbench.css'

const statuses:Record<string,string>={pending:'待独立核对',reviewed:'已核对原记录',voided:'已作废，原件保留',unknown:'先后或依据待核查'}
const date=(value:string)=>new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
type Directory=Awaited<ReturnType<typeof handlingApi.directory>>['data']
type Target={id:number;revision:number;sha:string}
type Mode={kind:'record'|'review'|'void';target:Target;record?:HandlingRecord}

function PackageDialog({initialLot,onClose,onSaved}:{initialLot:string;onClose:()=>void;onSaved:(id:number)=>void}) {
 const [reader]=useState(()=>createLatestReader<Awaited<ReturnType<typeof handlingApi.lot>>['data']>())
 const [basis,setBasis]=useState<ReadState<Awaited<ReturnType<typeof handlingApi.lot>>['data']>|null>(null)
 const [error,setError]=useState(''),[busy,setBusy]=useState(false),[blocked,setBlocked]=useState(false),[kind,setKind]=useState('msd')
 const submit=useSubmission()
 const select=useCallback((lot:MaterialLotDetail|null)=>{reader.cancel();setBasis(null);setBlocked(false);setError('');if(lot)void reader.read(()=>handlingApi.lot(lot.id).then(r=>r.data),setBasis)},[reader])
 useEffect(()=>()=>reader.cancel(),[reader])
 const save=async(event:React.FormEvent<HTMLFormElement>)=>{
  event.preventDefault();if(basis?.status!=='ready'||blocked||busy)return
  const f=new FormData(event.currentTarget);setBusy(true);setError('')
  try{const r=await handlingApi.create(submit({lot_id:basis.value.fields.id,lot_sha256:basis.value.sha256,code:String(f.get('code')),kind,label:String(f.get('label')),msl_label:kind==='msd'?String(f.get('msl_label')||''):'',quantity:f.get('quantity')||null,reference:String(f.get('reference')),evidence:String(f.get('evidence'))}));onSaved(r.data.id)}
  catch(cause){setError(submissionError(cause,'包装登记失败，请核对后重试。'));if(materialSourceNeedsReload(cause)){setBlocked(true);setBasis(null)}}finally{setBusy(false)}
 }
 return <RecordDialog title="登记物料实物包装" busy={busy} onClose={onClose} className="mf-handling-dialog"><form onSubmit={save}>
  {error&&<p role="alert" className="mf-source-warning">{error}{blocked&&' 请重新选择批次；标签输入保留。'}</p>}
  <LotSelector initialId={initialLot} busy={busy} onSelect={select}/>
  {basis?.status==='loading'&&<p role="status">正在核对批次原依据…</p>}{basis?.status==='error'&&<p role="alert">批次依据不可读，请重新选择。</p>}
  {basis?.status==='ready'&&<p className="mf-source-confirmation">{basis.value.fields.source_snapshot.name} / {basis.value.fields.supplier_lot}<br/>批次数量 {quantityText(basis.value.fields.received_quantity)} {basis.value.fields.unit} / 有效期 {basis.value.fields.expires_on||'未提供'}</p>}
  <fieldset disabled={busy}><legend>实际包装标签</legend><div className="mf-form-grid"><label>包装实物编号<input name="code" required minLength={2} maxLength={80} pattern="[A-Za-z0-9_.\-]+" placeholder="按实物独立编号，区分同批次多个包装"/></label><label>材料类型<select value={kind} onChange={e=>setKind(e.target.value)}><option value="msd">湿敏元器件 / PCB</option><option value="solder_paste">锡膏</option></select></label></div>
  <label>厂家型号与包装标签<input name="label" required minLength={2} maxLength={300}/></label>{kind==='msd'&&<label>标签 MSL 等级（按原标签，有依据时填写）<input name="msl_label" maxLength={80}/></label>}
  <label>本包装实际数量（原批次同单位，有依据时填写）<input name="quantity" type="number" min="0.000001" step="any"/></label><label>来料标签 / 原记录编号<input name="reference" required minLength={4} maxLength={300}/></label><label>包装登记依据<textarea name="evidence" required minLength={4} maxLength={4000} rows={3}/></label></fieldset>
  <p className="mf-muted">逐包装保留原标签。登记与处理核对分别留痕，包装数量不自动作为扣库或用料数量。</p><button className="mf-primary" disabled={busy||blocked||basis?.status!=='ready'}>保存实物包装</button>
 </form></RecordDialog>
}

export default function HandlingWorkbench({catalog}:{catalog:Catalog}) {
 const user=getUser(),allowed=!!user?.isAdmin
 const [params,setParams]=useSearchParams(),[refresh,setRefresh]=useState(0)
 const selected=Number(params.get('handling_package')||0),q=params.get('handling_q')||'',offset=Number(params.get('handling_offset')||0),lotId=Number(params.get('handling_lot')||0),scope=params.get('handling_scope')==='simulation'?'simulation':'actual',recordOffset=Number(params.get('handling_record_offset')||0)
 const [query,setQuery]=useState(q),[create,setCreate]=useState(false),[mode,setMode]=useState<Mode|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[blocked,setBlocked]=useState(false)
 const submit=useSubmission(),listKey=JSON.stringify([q,offset,lotId,refresh]),detailKey=JSON.stringify([selected,scope,recordOffset,refresh])
 const [listRead,setListRead]=useState<{key:string;state:ReadState<Directory>}|null>(null),[detailRead,setDetailRead]=useState<{key:string;state:ReadState<HandlingPackage>}|null>(null)
 const [listReader]=useState(()=>createLatestReader<Directory>()),[detailReader]=useState(()=>createLatestReader<HandlingPackage>())
 const page=listRead?.key===listKey&&listRead.state.status==='ready'?listRead.state.value:null,detail=detailRead?.key===detailKey&&detailRead.state.status==='ready'?detailRead.state.value:null
 const listError=listRead?.key===listKey&&listRead.state.status==='error',detailError=detailRead?.key===detailKey&&detailRead.state.status==='error'
 useEffect(()=>{if(!allowed)return;void listReader.read(()=>handlingApi.directory(q,offset,lotId||undefined).then(r=>r.data),state=>setListRead({key:listKey,state}));return()=>listReader.cancel()},[allowed,q,offset,lotId,refresh,listKey,listReader])
 useEffect(()=>{if(!allowed||!Number.isSafeInteger(selected)||selected<1)return;void detailReader.read(()=>handlingApi.detail(selected,scope,recordOffset).then(r=>r.data),state=>setDetailRead({key:detailKey,state}));return()=>detailReader.cancel()},[allowed,selected,scope,recordOffset,refresh,detailKey,detailReader])
 const update=(values:Record<string,string|null>)=>setParams(previous=>{const next=new URLSearchParams(previous);for(const [key,value]of Object.entries(values)){if(value!==null)next.set(key,value);else next.delete(key)}return next})
 const reread=()=>{setMode(null);setBlocked(false);setError('');setRefresh(v=>v+1)}
 const current=!!mode&&!!detail&&!blocked&&detail.id===mode.target.id&&detail.revision===mode.target.revision&&detail.content_sha256===mode.target.sha
 const open=(kind:Mode['kind'],record?:HandlingRecord)=>{if(!detail||blocked)return;setError('');setMode({kind,record,target:{id:detail.id,revision:detail.revision,sha:detail.content_sha256}})}
 const save=async(event:React.FormEvent<HTMLFormElement>)=>{
  event.preventDefault();if(!current||!mode||!detail||busy)return
  const f=new FormData(event.currentTarget);setBusy(true);setError('')
  try{
   if(mode.kind==='record'){const origin=String(f.get('origin'));await handlingApi.record(detail.id,submit({package_revision:mode.target.revision,package_sha256:mode.target.sha,operation:String(f.get('operation')),started_at:new Date(String(f.get('started_at'))).toISOString(),ended_at:f.get('ended_at')?new Date(String(f.get('ended_at'))).toISOString():null,origin,external_reference:origin==='import'?String(f.get('external_reference')||''):'',equipment_id:String(f.get('equipment_id')||''),process_id:String(f.get('process_id')||''),location:String(f.get('location')),temperature_c:f.get('temperature_c')||null,humidity_rh:f.get('humidity_rh')||null,reference:String(f.get('reference')),criterion_reference:String(f.get('criterion_reference')||''),evidence:String(f.get('evidence'))}))}
   else if(mode.record)await handlingApi.act(mode.record.id,submit({package_revision:mode.target.revision,revision:mode.record.revision,content_sha256:mode.record.content_sha256,action:mode.kind,reference:String(f.get('reference')),evidence:String(f.get('evidence'))}))
   reread()
  }catch(cause){setError(submissionError(cause,'物料处理保存失败，请核对后重试。'));if(materialSourceNeedsReload(cause)){setBlocked(true);setDetailRead(null)}}finally{setBusy(false)}
 }
 if(!allowed)return <div className="mf-reference-note"><strong>物料处理原记录</strong><p>当前需管理员登记逐包装标签和核对处理依据。完整岗位范围仍待配置。</p></div>
 return <>
  <section className="mf-handling-intro" aria-label="逐包装处理指引"><div><span>物料处理</span><h2>每个包装，一份连续履历。</h2><p>连接来料标签、实际处理与核对依据，沿包装追溯每一次变化。</p></div><ol><li><span>01</span><div><strong>确认包装身份</strong><p>原批次、独立编号与厂家标签</p></div></li><li><span>02</span><div><strong>记录实际处理</strong><p>起止时间、设备、地点与原值</p></div></li><li><span>03</span><div><strong>独立核对依据</strong><p>保留原件、核对与更正履历</p></div></li></ol></section>
  <div className="mf-toolbar mf-handling-toolbar"><label><input aria-label="查找实物包装" value={query} maxLength={100} onChange={e=>setQuery(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'){e.preventDefault();update({handling_q:query.trim(),handling_offset:null})}}} placeholder="包装编号、供应商或批次"/></label><button onClick={()=>update({handling_q:query.trim(),handling_offset:null})}>查找包装</button><button className="mf-text" disabled={busy} onClick={reread}>重新读取包装</button><button className="mf-primary" onClick={()=>setCreate(true)}>登记实物包装</button></div>
  {!!lotId&&<p className="mf-muted">物料批次 #{lotId} 的包装 <Link to={`/manufacturing?section=materials&lot=${lotId}`}>查看批次谱系</Link> <button className="mf-text" onClick={()=>update({handling_lot:null,handling_offset:null})}>全部批次</button></p>}
  <div className={'mf-handling-layout'+(selected?' selected':'')}><section className="mf-panel mf-handling-list" aria-label="实物包装目录">
   <header><h2>逐包装档案</h2><span>{page?`${page.total} 件`:'待核对'}</span></header>{listError?<p role="alert">包装目录暂不可读取，请重新读取。</p>:!page?<p role="status">正在读取包装目录…</p>:<>{page.items.map(p=><button key={p.id} aria-pressed={selected===p.id} onClick={()=>{setBlocked(false);update({handling_package:String(p.id),handling_record_offset:null})}}><strong>{p.code}</strong><span>{p.readable?p.label:'原包装或处理履历待核查'}</span><small>批次 #{p.lot_id} / {!p.readable?'类型待核查':p.kind==='solder_paste'?'锡膏':'湿敏物料'}{p.basis_current===false?' / 批次依据已变化':''}</small></button>)}{!page.items.length&&<div className="mf-empty"><h3>尚无匹配包装</h3><p>按实际来料标签逐件登记包装编号。</p></div>}<nav className="mf-source-page" aria-label="实物包装分页"><button disabled={!offset} onClick={()=>update({handling_offset:String(Math.max(0,offset-25))})}>上一页包装</button><span>{page.total?offset+1:0}–{offset+page.items.length} / {page.total}</span><button disabled={!page.has_more} onClick={()=>update({handling_offset:String(offset+25)})}>下一页包装</button></nav></>}
  </section><section className="mf-panel mf-handling-detail" aria-label="实物包装处理履历">
   {detail?<><header><div><h2>{detail.code}</h2><p>{detail.fields.label}</p></div><button className="mf-primary" disabled={!detail.basis_current||blocked} onClick={()=>open('record')}>登记处理记录</button></header><div className="mf-handling-body">
    <dl className="mf-source-fields"><div><dt>材料 / 包装数量</dt><dd>{detail.fields.kind==='solder_paste'?'锡膏':'湿敏元器件 / PCB'} / {quantityText(detail.fields.quantity)} {detail.lot.fields.unit}</dd></div><div><dt>原供应商 / 批次</dt><dd>{detail.lot.fields.supplier} / {detail.lot.fields.supplier_lot}</dd></div><div><dt>标签 MSL / 有效期</dt><dd>{detail.fields.msl_label||'未提供'} / {detail.lot.fields.expires_on||'未提供'}</dd></div></dl>
    {!detail.basis_current&&<p role="alert" className="mf-source-warning">原批次依据已变化，暂不能新增或核对处理记录。</p>}
    <p><Link to={`/manufacturing?section=materials&lot=${detail.lot_id}`}>查看原批次与该批次产品去向</Link></p><details><summary>包装原标签依据</summary><p>{detail.fields.reference}</p><p>{detail.fields.evidence}</p><small>{detail.created_by} / {date(detail.created_at)}</small></details>
    <div className="mf-handling-last"><strong>最后一条实际处理记录</strong>{detail.last_record?<p>{handlingOperations[detail.last_record.operation]} / {date(detail.last_record.occurred_at)}<br/>{statuses[detail.last_record.status]||'待核查'}{detail.last_record.same_time_records?' / 同时刻多条记录，先后待核查':''}</p>:<p>尚无实际记录；演示记录不计入此处。</p>}<small>记录时间与平台登记时间分开。{detail.assessment}</small></div>
    <div className="mf-handling-scope"><button aria-pressed={scope==='actual'} onClick={()=>update({handling_scope:null,handling_record_offset:null})}>实际原记录 {detail.actual_records}</button><button aria-pressed={scope==='simulation'} onClick={()=>update({handling_scope:'simulation',handling_record_offset:null})}>演示记录 {detail.simulation_records}</button></div>
    {detail.records.map(r=><article key={r.id} className="mf-handling-record"><header><h3>#{r.id} {handlingOperations[r.fields.operation]}</h3><span>{statuses[r.status]}</span></header><p>实际开始 {date(r.fields.started_at)}<br/>实际结束 {r.fields.ended_at?date(r.fields.ended_at):'未登记'} / 已登记区间 {r.duration_minutes===null?'未提供':quantityText(r.duration_minutes)+' 分钟'}</p><p>{r.fields.location} / {r.catalog.equipment?`${r.catalog.equipment.name} / ${r.fields.equipment_id}`:'未指定设备'} / {r.fields.process_id||'未指定工序'}</p><p>温度 {quantityText(r.fields.temperature_c)} ℃ / 相对湿度 {quantityText(r.fields.humidity_rh)} %RH</p><p>{r.fields.reference} / {r.fields.origin==='simulation'?'演示':r.fields.origin==='import'?'原系统导入 '+r.fields.external_reference:'人工登记'}<br/>适用资料 {r.fields.criterion_reference||'未提供，未判定适用条件'}</p><p>{r.fields.evidence}</p><small>{r.created_by} / 平台登记 {date(r.created_at)}</small>{!r.basis_current&&<p className="mf-source-warning">批次或目录原依据变化，不能核对为当前依据。</p>}
     <div className="mf-handling-actions"><button disabled={blocked||r.status!=='pending'||!r.basis_current||r.fields.origin==='simulation'||user?.username===r.created_by||user?.username===detail.created_by} onClick={()=>open('review',r)}>独立核对记录</button><button disabled={blocked||r.status==='voided'} onClick={()=>open('void',r)}>作废并保留原件</button></div>
     {r.status==='pending'&&(user?.username===r.created_by||user?.username===detail.created_by)&&<p className="mf-muted">包装登记人及处理记录人需由另一管理员核对。</p>}{r.actions.map(a=><div className="mf-handling-action" key={a.id}><strong>{a.fields.action==='review'?'独立核对':'作废原记录'} / {a.actor}</strong><p>{a.fields.reference} / {a.fields.evidence}</p><small>{date(a.created_at)}</small></div>)}
    </article>)}{!detail.records.length&&<p>当前范围尚无处理记录。</p>}
    <nav className="mf-source-page" aria-label="处理履历分页"><button disabled={!recordOffset} onClick={()=>update({handling_record_offset:String(Math.max(0,recordOffset-25))})}>上一页履历</button><span>{detail.records_total?recordOffset+1:0}–{recordOffset+detail.records.length} / {detail.records_total}</span><button disabled={!detail.has_more} onClick={()=>update({handling_record_offset:String(recordOffset+25)})}>下一页履历</button></nav>
   </div></>:<div className="mf-empty"><h2>{detailError||blocked?'原包装履历待核查':selected?'正在读取包装履历…':'选择一个实物包装'}</h2><p>{detailError||blocked?'旧依据已退出。重新读取成功后再打开操作表单。':'查看该包装的原标签、实际处理时间和独立核对历史。'}</p></div>}
  </section></div>
  {create&&<PackageDialog initialLot={lotId?String(lotId):''} onClose={()=>setCreate(false)} onSaved={id=>{setCreate(false);update({handling_package:String(id),handling_record_offset:null});setRefresh(v=>v+1)}}/>}
  {mode&&<RecordDialog title={mode.kind==='record'?'登记实际处理记录':mode.kind==='review'?'独立核对物料处理':'作废物料处理原记录'} busy={busy} onClose={()=>setMode(null)} className="mf-handling-dialog"><form onSubmit={save}>
   {error&&<p role="alert" className="mf-source-warning">{error}</p>}{!current&&<p role="alert" className="mf-source-warning">原履历需重新读取，输入保留，暂不能保存。<button type="button" onClick={reread}>重读包装后重新打开表单</button></p>}
   <fieldset disabled={busy}>{mode.kind==='record'&&<><div className="mf-form-grid"><label>处理类型<select name="operation">{Object.entries(handlingOperations).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label><label>记录来源<select name="origin"><option value="manual">人工登记</option><option value="import">原系统记录导入</option><option value="simulation">演示</option></select></label></div><label>原系统记录编号（导入时必填）<input name="external_reference" maxLength={300}/></label><div className="mf-form-grid"><label>实际开始时间（本地时区）<input type="datetime-local" step="1" name="started_at" required/></label><label>实际结束时间（已结束时填写）<input type="datetime-local" step="1" name="ended_at"/></label></div><label>实际设备<select name="equipment_id"><option value="">未指定</option>{catalog.equipment.map(e=><option key={e.id} value={e.id}>{e.name} / {e.id}</option>)}</select></label><label>对应工序<select name="process_id"><option value="">未指定</option>{catalog.processes.map(p=><option key={p.id} value={p.id}>{p.name} / {p.id}</option>)}</select></label><label>实际地点 / 容器位置<input name="location" required minLength={2} maxLength={200}/></label><div className="mf-form-grid"><label>原温度（℃，有依据时填写）<input name="temperature_c" type="number" step="any"/></label><label>原相对湿度（%RH，有依据时填写）<input name="humidity_rh" type="number" step="any" min="0" max="100"/></label></div><label>适用型号资料 / 规范编号（有依据时填写）<input name="criterion_reference" maxLength={300}/></label></>}
   <label>{mode.kind==='record'?'原处理记录编号':'核对 / 作废原记录编号'}<input name="reference" required minLength={4} maxLength={300}/></label><label>{mode.kind==='record'?'实际处理依据':'核对 / 作废依据'}<textarea name="evidence" required minLength={4} maxLength={4000} rows={4}/></label></fieldset><p className="mf-muted">核对只确认所登记的原记录。回温、干燥或重新封装不会自动重置湿敏寿命，也不代替生产适用判断。</p><button className="mf-primary" disabled={busy||!current}>{busy?'保存中…':'保存原记录'}</button>
  </form></RecordDialog>}
 </>
}
