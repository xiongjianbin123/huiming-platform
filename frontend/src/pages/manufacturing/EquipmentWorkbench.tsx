import {useEffect,useState} from 'react'
import {Link,useSearchParams} from 'react-router-dom'
import type {Catalog} from '../../api/manufacturing'
import {equipmentBoardApi} from './equipmentBoardApi'
import type {EquipmentBoard,EquipmentRow} from './equipmentBoardApi'
import {shownAssessment} from './signalFreshness'
import {submissionError} from './recordUtils'
import './EquipmentWorkbench.css'

const conditions:Record<string,string>={missing:'尚无状态来源',fresh:'有效期内且已核对',unreviewed:'声明待核对',expired:'采集已过期',void:'最新记录已作废',quality_unknown:'数据质量待核查',unknown:'原声明未知',conflict:'采集声明冲突',unreadable:'原记录待核查',unavailable:'来源暂不可读取'}
const states:Record<string,string>={running:'运行',idle:'空闲',fault:'故障',offline:'离线',unknown:'待核查'}
const sourceNames:Record<string,string>={signals:'状态来源',work:'关联工作',tooling:'工装履历',monitoring:'监控入口',calibration:'校准证书'}
const sourceStates:Record<string,string>={available:'可读取',partial:'完整性待核查',unavailable:'暂不可读取'}
const date=(value:string|null)=>value?new Date(value).toLocaleString('zh-CN',{hour12:false}):'未登记'
const count=(value:number|null)=>value===null?'待核查':String(value)
const original=(section:string,id?:string,value?:string|number)=>'/manufacturing?'+new URLSearchParams({section,...(id&&value!==undefined?{[id]:String(value)}:{})})

export default function EquipmentWorkbench({catalog,factory,refreshKey=0}:{catalog:Catalog;factory:string;refreshKey?:number}){
 const [params,setParams]=useSearchParams()
 const origin=params.get('equipment_origin')||'import',q=params.get('equipment_q')||'',category=params.get('equipment_category')||'',zone=params.get('zone')||'',equipment=params.get('equipment')||'',offsetValue=params.get('equipment_work_offset')||'0',offset=/^\d+$/.test(offsetValue)?Number(offsetValue):-1,filter=params.get('equipment_state')||''
 const key=JSON.stringify([origin,q,category,zone,equipment,offset])
 const [snapshot,setSnapshot]=useState<{key:string;data:EquipmentBoard;start:number}|null>(null),[error,setError]=useState<{key:string;text:string}|null>(null),[refresh,setRefresh]=useState(0),[clock,setClock]=useState(0)
 const data=snapshot?.key===key?snapshot.data:null,elapsed=snapshot?Math.max(0,clock-snapshot.start):0
 const update=(fields:Record<string,string>)=>setParams(previous=>{const next=new URLSearchParams(previous);next.set('section','equipment');for(const [k,v] of Object.entries(fields)){if(v)next.set(k,v);else next.delete(k)}return next})
 useEffect(()=>{let active=true;const start=performance.now();if(document.hidden)return;equipmentBoardApi.read({origin,q,category,zone,equipment,offset}).then(r=>{if(active){setSnapshot({key,data:r.data,start});setClock(performance.now());setError(null)}}).catch(e=>{if(active){setSnapshot(null);setError({key,text:submissionError(e,'设备关联暂不可读取，请重新读取。')})}});return()=>{active=false}},[origin,q,category,zone,equipment,offset,key,refresh,refreshKey])
 useEffect(()=>{const tick=window.setInterval(()=>setClock(performance.now()),250),poll=window.setInterval(()=>{if(!document.hidden)setRefresh(v=>v+1)},15000);const visible=()=>{setSnapshot(null);setError(null);setRefresh(v=>v+1)};document.addEventListener('visibilitychange',visible);window.addEventListener('focus',visible);window.addEventListener('pageshow',visible);return()=>{clearInterval(tick);clearInterval(poll);document.removeEventListener('visibilitychange',visible);window.removeEventListener('focus',visible);window.removeEventListener('pageshow',visible)}},[])
 const assessment=(row:EquipmentRow)=>shownAssessment(row.assessment,data?.checked_at||'',elapsed)
 const status=(row:EquipmentRow)=>{const a=assessment(row);return a.state==='fresh'?`${origin==='manual'?'观察':'导入'}声明：${states[a.effective_state]||'未知'}`:conditions[a.state]||'当前状态待核查'}
 const rows=(data?.items||[]).filter(row=>!filter||filter==='fresh'&&assessment(row).state==='fresh'||filter==='attention'&&['expired','conflict','unreadable','unavailable','quality_unknown','void'].includes(assessment(row).state)||filter==='work'&&(row.work_count===null||row.work_count>0)||filter==='missing'&&assessment(row).state==='missing')
 const selected=data?.selected,selectedRow=selected?.row,e=selectedRow?.equipment,current=selected?.current,latest=current?.latest,calibration=selected?.calibration
 const failed=error?.key===key?error.text:''
 return <div className="eb-workbench">
  <form className="eb-filters" onSubmit={event=>{event.preventDefault();update({equipment_q:String(new FormData(event.currentTarget).get('q')||'').trim(),equipment_work_offset:''})}}>
   <label className="eb-search">查找设备<input key={q} name="q" defaultValue={q} maxLength={120} placeholder="设备名称、编号、型号或工序" /></label>
   <label>状态来源<select aria-label="状态来源" value={origin} onChange={event=>update({equipment_origin:event.target.value})}><option value="import">接口导入记录</option><option value="manual">现场观察记录</option></select></label>
   <label>设备类别<select aria-label="设备类别" value={category} onChange={event=>update({equipment_category:event.target.value})}><option value="">全部设备</option><option value="production">生产设备</option><option value="inspection">检验设备</option></select></label>
   <label>基地区域<select aria-label="基地区域" value={zone} onChange={event=>update({zone:event.target.value})}><option value="">全部区域</option>{catalog.zones.map(z=><option key={z.id} value={z.id}>{z.name}</option>)}</select></label>
   <label>关注范围<select aria-label="关注范围" value={filter} onChange={event=>update({equipment_state:event.target.value})}><option value="">全部档案</option><option value="fresh">有效期内且已核对</option><option value="attention">状态依据待处理</option><option value="work">存在关联工作或数量待核查</option><option value="missing">尚无状态来源</option></select></label>
   <button className="mf-primary">查找</button><button type="button" onClick={()=>{setSnapshot(null);setRefresh(v=>v+1)}}>重新读取</button>
  </form>
  {failed&&<p className="mf-source-warning" role="alert">{failed} 当前记录待重新核对。</p>}
  {!data&&!failed&&<p role="status">正在核对设备关联来源…</p>}
  {data&&<>
   <p className="eb-scope">{rows.length} / {catalog.equipment.length} 项台账设备符合筛选。状态按{origin==='manual'?'现场观察':'接口导入'}原记录显示；采集时间与有效期决定当前可用性。</p>
   <div className="eb-layout">
    <section className="eb-directory" aria-label="设备档案目录"><header><h2>基地设备</h2><small>生产与检验</small></header>
     {!rows.length&&<p className="eb-empty">当前筛选没有设备。可清空关键词或调整区域。</p>}
     {rows.map(row=>{const a=assessment(row);return <button key={row.equipment.id} className={'eb-device'+(row.equipment.id===equipment?' selected':'')} aria-pressed={row.equipment.id===equipment} onClick={()=>update({equipment:row.equipment.id,equipment_work_offset:''})}>
      <span className="eb-device-heading"><strong>{row.equipment.name}</strong><small>{row.equipment.id}</small></span><span className="eb-device-place">{row.zone_name} / {row.process_name||'工序关联待补充'}</span>
      <span className={'eb-state state-'+(a.state==='fresh'?a.effective_state:'unknown')}>{status(row)}</span>
      <span className="eb-device-counts">关联工作 {count(row.work_count)} · 工装 {count(row.tooling_count)} · 监控入口 {count(row.monitoring_count)}</span>
     </button>})}
    </section>
    <section className="eb-detail" aria-label="设备关联档案">
     {!e||!selected||!selectedRow?<div className="eb-empty"><h2>选择一台设备</h2><p>把当前状态来源、关联工作与原始依据放在同一处。</p></div>:<>
      {!rows.some(row=>row.equipment.id===e.id)&&<p className="eb-notice">正在查看的设备不在当前筛选清单内，详情仍保留。</p>}
      <header className="eb-equipment-header"><div><small>{e.id} / {e.category==='inspection'?'检验设备':'生产设备'}</small><h2>{e.name}</h2><p>{selectedRow.zone_name} / {selectedRow.process_name||'工序关联待补充'}</p></div><a href={`${factory}?equipment=${encodeURIComponent(e.id)}`} target="_blank" rel="noopener noreferrer">三维定位</a></header>
      <div className="eb-metadata"><span>品牌<strong>{e.brand||'待补充'}</strong></span><span>型号<strong>{e.model||'待补充'}</strong></span><span>工序编号<strong>{e.sopId||'待补充'}</strong></span></div>
      <p className="eb-description">{e.description}</p>{e.factoryPlacement==='pending'&&<p className="eb-notice">三维位置待确认。{e.positionEvidence?.note}</p>}
      <nav className="eb-related-strip" aria-label="设备关联入口"><a href="#eb-work">关联工作 {count(selectedRow.work_count)} 项</a><a href="#eb-tooling">适用工装 {count(selectedRow.tooling_count)} 件</a><a href="#eb-monitoring">监控入口 {count(selectedRow.monitoring_count)} 个</a></nav>
      <section className="eb-status-panel" aria-label="当前设备状态依据"><header><h3>当前状态依据</h3><Link to={original('signals','equipment',e.id)+`&signal_origin=${encodeURIComponent(origin)}`}>状态履历</Link></header>
       <strong className={'eb-state state-'+(assessment(selectedRow).state==='fresh'?assessment(selectedRow).effective_state:'unknown')}>{status(selectedRow)}</strong>
       {latest?<><p>{latest.payload.source_name} / 原设备编码 {latest.payload.external_device_id||'现场观察'}</p><dl><div><dt>实际采集</dt><dd>{date(latest.payload.observed_at)}</dd></div><div><dt>有效期至</dt><dd>{date(latest.expires_at)}</dd></div></dl><p>{latest.payload.evidence}</p><Link to={original('signals','signal_record',latest.id)+`&signal_origin=${encodeURIComponent(origin)}`}>读取原声明 #{latest.id}</Link></>:<p>{current?.problems.length?'原记录存在完整性问题，请核查状态履历。':'可在状态工作台登记并核对实际来源。'}</p>}
       <small>记录声明不代表平台已建立现场设备连接。返回页面会重新核对；有效期不会因核对或刷新延长。</small>
      </section>
      <section className="eb-work-section" id="eb-work"><header><h3>当前可读关联工作 <small>{count(selected.work_total)} 项</small></h3><Link to={original('tasks')}>运营待办</Link></header>
       {selected.work_total===null&&<p className="eb-notice">完整数量待核查；当前可读 {selected.readable_work_total} 项，可逐条查看原记录。</p>}
       {selected.work.map(task=><article className="eb-task" key={task.kind+':'+task.id}><div><Link to={task.href}>{task.title}</Link>{task.past_due&&<b>已逾期</b>}</div><p>{task.next_step}</p><small>当前责任 {task.owner||'待分派'}{task.deadline&&' / '+task.deadline_label+' '+date(task.deadline)}{task.assignment?.problem&&' / '+task.assignment.problem}</small>{task.review&&<small>{task.review_entry.reason}</small>}</article>)}
       {!selected.work.length&&<p className="eb-empty">{selected.readable_work_total?'此页没有记录，请返回上一页。':selected.work_total===null?'当前未读到可明确关联的工作，请核查来源。':'暂无当前可读且明确关联本设备的工作。'}</p>}
       <nav className="eb-pagination" aria-label="关联工作分页"><button disabled={!offset} onClick={()=>update({equipment_work_offset:String(Math.max(0,offset-25))})}>上一页工作</button><span>{Math.min(offset+1,selected.readable_work_total)}–{Math.min(offset+selected.work.length,selected.readable_work_total)} / 可读 {selected.readable_work_total}</span><button disabled={!selected.has_more} onClick={()=>update({equipment_work_offset:String(offset+25)})}>下一页工作</button></nav>
      </section>
      <div className="eb-support">
       <section id="eb-tooling"><header><h3>适用工装 <small>{count(selectedRow.tooling_count)} 件</small></h3><Link to={original('tooling','tool_equipment',e.id)}>全部工装</Link></header>{selected.tooling.map(tool=><p key={tool.id}><Link to={original('tooling','tool_id',tool.id)}>{tool.title}</Link><small>{tool.physical_serial} / 已登记次数 {tool.analysis.registered_count??'待核查'} / 剩余 {tool.analysis.remaining??'待核查'}</small></p>)}{!selected.tooling.length&&<p>{selectedRow.tooling_count===null?'工装来源待核查。':'尚无适用工装登记。'}</p>}{selected.readable_tooling_total>10&&<p>显示前10件；可读共 {selected.readable_tooling_total} 件，进入全部工装继续核查。</p>}<small>适用关系不代表工装已安装。接近或达到限值 {count(selectedRow.tooling_attention)} 件。</small></section>
       <section id="eb-monitoring"><header><h3>已核对监控入口 <small>{count(selectedRow.monitoring_count)} 个</small></h3><Link to={original('monitoring','monitor_equipment',e.id)+'&monitor_state=approved'}>全部入口</Link></header>{selected.monitoring.map(item=><p key={item.id}><Link to={item.href}>{item.name}</Link></p>)}{!selected.monitoring.length&&<p>{selectedRow.monitoring_count===null?'监控登记来源待核查。':'尚无已核对且明确关联本设备的入口。'}</p>}{selected.readable_monitoring_total>10&&<p>显示前10个；可读共 {selected.readable_monitoring_total} 个，进入全部入口继续核查。</p>}<small>在原系统登录；入口数量不表示摄像头台数或在线状态。</small></section>
       <section><header><h3>校准证书</h3><Link to={original('care','care_equipment',e.id)}>设备维护</Link></header>{calibration?<><p><Link to={original('care','task',calibration.task_id)}>{calibration.certificate}</Link></p><p>{calibration.valid_from} 至 {calibration.valid_until} / {({valid:'证书期限内',expired:'证书已过期',not_yet_valid:'尚未到生效日期'} as Record<string,string>)[calibration.status]||'待核查'}</p><small>提交 {calibration.submitted_by} / 核验 {calibration.reviewer}</small>{!calibration.independent_review&&<p className="eb-notice">历史记录由同一人提交并核验，需要核查独立性。</p>}</>:<p>{data.sources.calibration.state==='available'?'尚无平台可读取的当前校准证书。':'校准原记录待核查，不沿旧证书显示。'}</p>}<small>平台记录需结合原证书及实际检验适用范围核查。</small></section>
       <section><header><h3>工艺与原件</h3><Link to={original('engineering','equipment',e.id)}>工程资料</Link></header>{e.sopId&&<p><Link to={original('processes','process',e.sopId)}>{selectedRow.process_name}</Link></p>}<p>沿正式工艺版本和检验依据查看作业范围。</p><Link to={original('routes')}>工艺版本</Link></section>
      </div>
     </>}
    </section>
   </div>
   <details className="eb-sources" open={Object.values(data.sources).some(s=>s.state!=='available')}><summary>来源与当前可读范围</summary><div>{Object.entries(data.sources).map(([name,s])=><p key={name}>{sourceNames[name]}：{sourceStates[s.state]} {s.problem}</p>)}</div><p>未明确关联设备的可读工作 {count(data.unbound_readable_work)} 项。权限范围内各来源：{data.work_scopes.map(s=>s.label+'（'+(s.state==='restricted'?'权限不可读':s.state==='unavailable'?'来源待核查':'可读')+'）').join('、')}。</p><small>{data.basis}</small></details>
  </>}
 </div>
}
