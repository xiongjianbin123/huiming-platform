import {useCallback,useEffect,useRef,useState} from 'react'
import {Link,useSearchParams} from 'react-router-dom'
import {VideoCameraOutlined} from '@ant-design/icons'
import {isAxiosError} from 'axios'
import RecordDialog from './RecordDialog'
import {submissionError,useSubmission} from './recordUtils'
import {monitoringApi,monitoringStates,monitoringWebsite} from './monitoringApi'
import type {MonitoringFields,MonitoringList,MonitoringRecord,MonitoringScope} from './monitoringApi'
import './MonitoringWorkbench.css'

const time=(v:string)=>new Date(v).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
const empty:MonitoringFields={name:'',kind:'platform',url:'',login_url:'',embed_enabled:false,equipment_ids:[],zone_ids:[],reference:'',evidence:''}
type Form=({type:'create';fields:MonitoringFields;scope:MonitoringScope;error:string}|{type:'approve'|'retire';target:MonitoringRecord;reference:string;evidence:string;error:string})&{blocked?:boolean}

const permitted=(f:Form)=>!f.blocked&&(f.type==='create'
  ?f.fields.equipment_ids.every(id=>f.scope.equipment.some(e=>e.id===id))&&f.fields.zone_ids.every(id=>f.scope.zones.some(z=>z.id===id))
  :f.target.viewer.is_admin&&f.target.status!=='retired'&&(f.type==='retire'||f.target.status==='draft'&&f.target.source_current&&f.target.created_by!==f.target.viewer.username))

export default function MonitoringWorkbench({refreshKey=0}:{refreshKey?:number}) {
  const [params,setParams]=useSearchParams(),q=params.get('monitor_q')||'',state=params.get('monitor_state')||'',id=params.get('monitor_id')||'',equipment=params.get('monitor_equipment')||''
  const n=Number(params.get('monitor_offset')||0),offset=Number.isInteger(n)&&n>=0&&n<=5000?n:0
  const [list,setList]=useState<MonitoringList|null>(null),[target,setTarget]=useState<MonitoringRecord|null>(null),[scope,setScope]=useState<MonitoringScope|null>(null)
  const [error,setError]=useState(''),[detailError,setDetailError]=useState(''),[busy,setBusy]=useState(false),[saving,setSaving]=useState(false),[form,setForm]=useState<Form|null>(null)
  const [frame,setFrame]=useState<{id:number;sha:string;url:string}|null>(null)
  const sequence=useRef(0),forms=useRef(0),viewer=useRef(''),submission=useSubmission()
  const close=useCallback(()=>{++forms.current;setForm(null);setSaving(false)},[])
  const cancel=useCallback(()=>{++sequence.current;++forms.current},[])
  const load=useCallback(async()=>{
    const epoch=++sequence.current;setBusy(true);setError('');setDetailError('')
    try{const [a,s]=await Promise.all([monitoringApi.listing(q,state,offset,equipment),monitoringApi.scope()]);if(epoch!==sequence.current||document.hidden)return
      if(viewer.current&&viewer.current!==a.data.viewer.username||!a.data.viewer.is_admin)close()
      viewer.current=a.data.viewer.username;setList(a.data);setScope(s.data)
      if(id){try{const r=await monitoringApi.detail(id);if(epoch===sequence.current&&!document.hidden){setTarget(r.data);setFrame(f=>r.data.ready&&f?.id===r.data.id&&f.sha===r.data.content_sha256?f:null)}}catch(cause){if(epoch===sequence.current){setTarget(null);setFrame(null);setDetailError(submissionError(cause,'入口暂不可读取，旧访问入口已清除。'));close()}}}else{setTarget(null);setFrame(null)}
    }catch(cause){if(epoch===sequence.current){setList(null);setScope(null);setTarget(null);setFrame(null);close();setError(submissionError(cause,'监控入口暂不可读取，旧内容已清除。'))}}
    finally{if(epoch===sequence.current)setBusy(false)}
  },[q,state,offset,id,equipment,close])
  useEffect(()=>{
    if(!document.hidden)void load()
    const reread=()=>{if(!document.hidden)void load()}
    const visibility=()=>{cancel();setList(null);setTarget(null);setScope(null);setFrame(null);close();if(!document.hidden)void load()}
    const timer=window.setInterval(reread,15000)
    document.addEventListener('visibilitychange',visibility);window.addEventListener('focus',reread);window.addEventListener('pageshow',reread)
    return()=>{cancel();window.clearInterval(timer);document.removeEventListener('visibilitychange',visibility);window.removeEventListener('focus',reread);window.removeEventListener('pageshow',reread)}
  },[load,close,cancel,refreshKey])
  const go=(nextQ=q,nextState=state,start=0,nextId=id,nextEquipment=equipment)=>setParams({section:'monitoring',...(nextEquipment?{monitor_equipment:nextEquipment}:{}),...(nextQ?{monitor_q:nextQ}:{}),...(nextState?{monitor_state:nextState}:{}),...(start?{monitor_offset:String(start)}:{}),...(nextId?{monitor_id:nextId}:{})})
  const open=async(type:'approve'|'retire')=>{
    if(!id)return;const epoch=++forms.current;setSaving(true)
    try{const r=await monitoringApi.detail(id);if(epoch!==forms.current||document.hidden)return
      if(!r.data.viewer.is_admin){close();return}setTarget(r.data);setForm({type,target:r.data,reference:'',evidence:'',error:''})
    }catch(cause){if(epoch===forms.current){setTarget(null);setFrame(null);setDetailError(submissionError(cause,'入口依据暂不可读取。'))}}
    finally{if(epoch===forms.current)setSaving(false)}
  }
  const save=async(event:React.FormEvent)=>{
    event.preventDefault();if(!form||saving||!permitted(form))return
    const f=form,epoch=++forms.current;setSaving(true)
    try{let r
      if(f.type==='create'){const body={...f.fields,login_url:f.fields.login_url||f.fields.url,source_sha256:f.scope.source_sha256};r=await monitoringApi.create({...body,...submission(body)})}
      else {const body={revision:f.target.revision,content_sha256:f.target.content_sha256,action:f.type,reference:f.reference,evidence:f.evidence};r=await monitoringApi.action(f.target.id,{...body,...submission(body)})}
      if(epoch===forms.current){close();setFrame(null);go(q,state,offset,String(r.data.id));void load()}
    }catch(cause){if(epoch===forms.current){if(isAxiosError(cause)&&[401,403,404].includes(cause.response?.status||0)){close();setTarget(null);setFrame(null);setList(null)}else {setFrame(null);setForm({...f,blocked:isAxiosError(cause)&&[409,503].includes(cause.response?.status||0),error:submissionError(cause,'提交未确认，原输入已保留。')})}}}
    finally{if(epoch===forms.current)setSaving(false)}
  }
  const rereadForm=async()=>{
    if(!form)return;const f=form,epoch=++forms.current;setSaving(true)
    try{if(f.type==='create'){const r=await monitoringApi.scope();if(epoch===forms.current)setForm({...f,scope:r.data,blocked:false,error:'目录已重读，已保留输入；请重新核对设备与区域。'})}
      else{const r=await monitoringApi.detail(String(f.target.id));if(epoch===forms.current){if(!r.data.viewer.is_admin||r.data.viewer.username!==f.target.viewer.username)close();else {setTarget(r.data);setForm({...f,target:r.data,blocked:false,error:r.data.status==='retired'?'入口已停用，原输入保留，不能重复保存。':'已重读当前入口并保留输入，请核对后再保存。'})}}}}
    catch(cause){if(epoch===forms.current){setTarget(null);setFrame(null);if(isAxiosError(cause)&&[401,403,404].includes(cause.response?.status||0))close();else setForm({...f,blocked:true,error:submissionError(cause,'当前依据暂不可读取，原输入已保留；重读成功前暂停保存。')})}}
    finally{if(epoch===forms.current)setSaving(false)}
  }
  const links=target?.ready&&target.fields?{url:monitoringWebsite(target.fields.url,window.location.origin),login:monitoringWebsite(target.fields.login_url,window.location.origin)}:null
  const frameVisible=!!(target?.ready&&target.fields?.embed_enabled&&frame?.id===target.id&&frame.sha===target.content_sha256&&links?.url===frame.url)
  return <div className="mfm-workbench">
    <section className="mfm-intro"><div><VideoCameraOutlined/><h2>沿基地位置，进入现场监控。</h2><p>关联已有设备与区域，使用监控平台或录像机自己的登录页面。</p></div><button className="mf-primary" disabled={!list?.viewer.is_admin||!scope||busy} onClick={()=>{if(scope)setForm({type:'create',fields:{...empty},scope,error:''})}}>登记监控入口</button></section>
    <form className="mfm-find" key={q} onSubmit={e=>{e.preventDefault();go(String(new FormData(e.currentTarget).get('q')||'').trim())}}><label>查找入口<input name="q" defaultValue={q} maxLength={120} placeholder="名称、编号、设备或区域"/></label><label>登记状态<select value={state} onChange={e=>go(q,e.target.value)}><option value="">当前可读范围</option><option value="approved">已核对</option>{list?.viewer.is_admin&&<><option value="draft">待核对</option><option value="retired">已停用</option></>}</select></label><label>明确适用设备<select aria-label="明确适用设备" value={equipment} onChange={e=>go(q,state,0,id,e.target.value)}><option value="">全部台账设备</option>{scope?.equipment.map(e=><option key={e.id} value={e.id}>{e.name} / {e.id}</option>)}</select></label><button>查找</button><button type="button" disabled={busy} onClick={()=>void load()}>重新读取</button></form>
    {error&&<p className="mfm-warning" role="alert">{error}</p>}{busy&&!list&&<p role="status">正在核对监控入口…</p>}
    {list&&<><p className="mfm-count">{list.total} 个符合筛选的入口 · 已核对且目录依据一致 {list.counts.ready} 个 · 联网与画面需到原系统核查</p>{list.partial&&<p className="mfm-warning">{list.problems_total} 项原件或履历待核查，当前数量仅覆盖可核对入口。</p>}
    <div className="mfm-layout"><section className="mfm-list" aria-label="监控入口清单">{list.items.map(item=><button key={item.id} aria-pressed={id===String(item.id)} onClick={()=>{setTarget(null);setFrame(null);close();go(q,state,offset,String(item.id))}}><small>{item.fields?.kind==='recorder'?'录像机':'监控平台'} #{item.id}</small><h3>{item.fields?.name||'入口依据待核查'}</h3><p>{item.catalog_snapshot?.zones.map(z=>z.name).join(' / ')||'未指定区域'}</p><span>{monitoringStates[item.status]||'状态待核查'}{!item.source_current?' · 目录变化':''}</span></button>)}{!list.items.length&&<div className="mfm-empty"><VideoCameraOutlined/><h3>尚无当前可读入口</h3><p>{list.viewer.is_admin?'登记实际网页地址，并由另一位已有授权管理员核对。':'已核对的监控入口将在这里显示。'}</p></div>}<nav className="mfm-pages" aria-label="监控入口分页"><button disabled={!offset} onClick={()=>go(q,state,Math.max(0,offset-25))}>上一页入口</button><span>{list.total?offset+1:0}–{Math.min(offset+25,list.total)} / {list.total}</span><button disabled={!list.has_more||offset+25>5000} onClick={()=>go(q,state,offset+25)}>下一页入口</button></nav></section>
      <section className="mfm-detail" aria-label="监控入口详情">{detailError&&<p className="mfm-warning" role="alert">{detailError}</p>}{target?<><header><small>入口 #{target.id} · {monitoringStates[target.status]}</small><h3>{target.fields?.name||'入口依据待核查'}</h3></header>{target.problem&&<p className="mfm-warning">{target.problem}</p>}
        <div className="mfm-view"><VideoCameraOutlined/><h4>{target.ready?'在原系统核查实时画面':'当前入口尚不能访问'}</h4><p>入口登记和核对不代表摄像头在线。账号、密码和验证码在原系统输入。</p>{links?.login&&<a className="mf-primary" href={links.login} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">打开原系统登录页</a>}{links?.url&&<a href={links.url} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">在新窗口打开监控页面</a>}{links?.url&&target.fields?.embed_enabled&&<button onClick={()=>setFrame({id:target.id,sha:target.content_sha256,url:links.url})}>在本页打开原系统窗口</button>}</div>
        {frameVisible&&frame&&<div className="mfm-frame"><button onClick={()=>setFrame(null)}>关闭嵌入窗口</button><p>此窗口显示原网站。若登录、画面或嵌入被原网站/浏览器限制，请使用新窗口登录；平台不判断窗口加载为在线。</p><iframe title={target.fields?.name+' 原系统窗口'} src={frame.url} sandbox="allow-scripts allow-forms allow-popups" referrerPolicy="no-referrer" allow="fullscreen"/></div>}
        {target.catalog_snapshot&&<div className="mfm-bindings"><h4>关联基地对象</h4>{target.catalog_snapshot.zones.map(z=><span key={z.id}>{z.name} / {z.id}</span>)}{target.catalog_snapshot.equipment.map(e=><Link key={e.id} to={`/manufacturing?section=equipment&equipment=${e.id}`}>{e.name} / {e.id}</Link>)}</div>}
        {target.fields&&<details><summary>登记地址与原依据</summary><p>{target.fields.url}</p><p>登录页 {target.fields.login_url}</p><p>依据 {target.fields.reference}</p><p>{target.fields.evidence}</p></details>}
        {target.viewer.is_admin&&target.status!=='retired'&&<div className="mfm-actions"><button disabled={saving||target.status!=='draft'||!target.source_current||target.created_by===target.viewer.username} onClick={()=>void open('approve')}>核对并启用入口</button><button disabled={saving} onClick={()=>void open('retire')}>停用入口</button>{target.status==='draft'&&target.created_by===target.viewer.username&&<p>由另一位已有授权管理员核对；平台不会新建或授予账号权限。</p>}</div>}
        <h4>登记与核对履历</h4><p>{target.created_by} · 登记于 {time(target.created_at)}</p>{target.actions.map(a=><article className="mfm-history" key={a.id}><strong>{a.action==='approve'?'核对并启用':'停用入口'} · 修订 {a.revision}</strong><p>{a.evidence}</p><small>{a.reference} · {a.actor} · {time(a.created_at)}</small></article>)}<small>读取于 {time(target.checked_at)} · 原系统连接尚未由平台采集</small>
      </>:!detailError&&<div className="mfm-empty"><VideoCameraOutlined/><h3>选择一个监控入口</h3><p>查看基地关联、原系统登录方式和每次核对履历。</p></div>}</section></div><p className="mfm-note">{list.basis} 页面可见时每15秒重读；返回页面会重新核对。需要改地址时，登记新入口并停用旧入口，原履历保留。</p></>}
    {form&&<RecordDialog title={form.type==='create'?'登记监控入口':form.type==='approve'?'核对并启用入口':'停用监控入口'} busy={saving} onClose={close} className="mfm-dialog"><form onSubmit={save}>{form.type==='create'?<><label>入口名称<input required minLength={2} maxLength={100} value={form.fields.name} onChange={e=>setForm({...form,fields:{...form.fields,name:e.target.value}})}/></label><label>入口类型<select value={form.fields.kind} onChange={e=>setForm({...form,fields:{...form.fields,kind:e.target.value as MonitoringFields['kind']}})}><option value="platform">监控平台</option><option value="recorder">录像机网页</option></select></label><label>监控网页地址<input type="url" required maxLength={2000} value={form.fields.url} onChange={e=>setForm({...form,fields:{...form.fields,url:e.target.value}})} placeholder="http:// 或 https://"/></label><label>原系统登录页（留空沿监控地址）<input type="url" maxLength={2000} value={form.fields.login_url} onChange={e=>setForm({...form,fields:{...form.fields,login_url:e.target.value}})}/></label><label className="mfm-check"><input type="checkbox" checked={form.fields.embed_enabled} onChange={e=>setForm({...form,fields:{...form.fields,embed_enabled:e.target.checked}})}/>预留本页嵌入窗口（仍需原网站允许）</label><p>只登记不含账号、密码或登录令牌的网址。登录在原系统完成。</p>
      <fieldset className="mfm-scopes"><legend>关联区域（沿三维基地）</legend>{form.scope.zones.map(z=><label key={z.id}><input type="checkbox" checked={form.fields.zone_ids.includes(z.id)} onChange={e=>setForm({...form,fields:{...form.fields,zone_ids:e.target.checked?[...form.fields.zone_ids,z.id]:form.fields.zone_ids.filter(x=>x!==z.id)}})}/>{z.name} / {z.id}</label>)}</fieldset><fieldset className="mfm-scopes"><legend>关联设备（不推定现场摄像头映射）</legend>{form.scope.equipment.map(e=><label key={e.id}><input type="checkbox" checked={form.fields.equipment_ids.includes(e.id)} onChange={event=>setForm({...form,fields:{...form.fields,equipment_ids:event.target.checked?[...form.fields.equipment_ids,e.id]:form.fields.equipment_ids.filter(x=>x!==e.id)}})}/>{e.name} / {e.id}</label>)}</fieldset>
      <label>登记依据或编号<input required minLength={4} maxLength={300} value={form.fields.reference} onChange={e=>setForm({...form,fields:{...form.fields,reference:e.target.value}})}/></label><label>地址来源与关联说明<textarea required minLength={4} maxLength={2000} rows={3} value={form.fields.evidence} onChange={e=>setForm({...form,fields:{...form.fields,evidence:e.target.value}})}/></label></>:<><p>入口 {form.target.fields?.name||'#'+form.target.id} · 当前修订 {form.target.revision}</p><label>核对 / 停用依据编号<input required minLength={4} maxLength={300} value={form.reference} onChange={e=>setForm({...form,reference:e.target.value})}/></label><label>核对 / 停用说明<textarea required minLength={4} maxLength={2000} rows={3} value={form.evidence} onChange={e=>setForm({...form,evidence:e.target.value})}/></label><p>请在原系统确认地址、登录方式与关联范围；此次核对不代表平台已验证实时联网。</p></>}{form.error&&<p className="mfm-warning" role="alert">{form.error}</p>}<div className="mfm-actions"><button type="button" disabled={saving} onClick={()=>void rereadForm()}>重新核对提交依据</button><button className="mf-primary" disabled={saving||!permitted(form)}>{saving?'正在保存…':'保存登记'}</button></div></form></RecordDialog>}
  </div>
}
