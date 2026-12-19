import { useEffect,useState } from 'react'
import { Link } from 'react-router-dom'
import client from '../../api/client'
import './ProductActivity.css'

interface ActivityFacet {kind:string;label:string;state:'available'|'unavailable'|'restricted';count:number|null;statuses:Record<string,number>;items:{id:string;label:string;status:string;href:string}[];detail:string}
interface Activity {product_id:string;checked_at:string;viewer:{username:string;is_admin:boolean};facets:ActivityFacet[];basis:string}
const labels:Record<string,string>={draft:'草案',pending_review:'待核验',reviewed:'已登记核对',retired:'已停用',recording:'记录中',held:'待处置',open:'待调查',investigating:'调查中',resolved:'已登记核验',planned:'已登记计划',in_progress:'执行中',closed:'已结束',canceled:'已取消',released:'当前放行有效',rejected:'已退回',revoked:'已撤回',evidence_changed:'放行依据变化',source_changed:'交付依据变化',submitted:'待内容核对',withdrawn:'已撤回',first_record:'首次检验',retest_record:'复测记录',pass:'通过记录',fail:'失败记录'}

export default function ProductActivity({productId}:{productId:string}){
 const workspaces:Record<string,string>={routes:'/manufacturing?section=routes&product='+encodeURIComponent(productId),units:'/manufacturing?section=trace&product='+encodeURIComponent(productId),inspections:'/manufacturing?section=quality&quality_product='+encodeURIComponent(productId),issues:'/manufacturing?section=issues',laboratory:'/manufacturing?section=laboratory',releases:'/manufacturing?section=releases',delivery:'/manufacturing?section=delivery'}
 const [data,setData]=useState<Activity|null>(null),[error,setError]=useState(''),[retry,setRetry]=useState(0)
 useEffect(()=>{
  let active=true,run=0,controller:AbortController|undefined
  const clear=()=>{++run;controller?.abort();setData(null);setError('')}
  const load=async()=>{
   ++run;controller?.abort();setError('');if(document.hidden){setData(null);return}
   const epoch=run;controller=new AbortController()
   try{
    const res=await client.get<Activity>('/api/manufacturing/products/'+encodeURIComponent(productId)+'/activity',{signal:controller.signal,quietConnectionErrors:true})
    if(active&&epoch===run){if(res.data.product_id!==productId)throw new Error('identity');setData(res.data)}
   }catch(e){if(active&&epoch===run&&!controller.signal.aborted){setData(null);setError(e instanceof Error&&e.message==='identity'?'产品关联不一致，请重新读取。':'业务记录暂时无法读取，请重试；旧状态已收起。')}}
  }
  void load();const timer=window.setInterval(()=>void load(),15000)
  const visible=()=>{clear();if(!document.hidden)void load()}
  document.addEventListener('visibilitychange',visible);window.addEventListener('pageshow',visible)
  return()=>{active=false;++run;controller?.abort();window.clearInterval(timer);document.removeEventListener('visibilitychange',visible);window.removeEventListener('pageshow',visible)}
 },[productId,retry])
 return <section className="mpca" aria-label="产品业务状态"><header><div><h3>产品业务状态</h3><p>从现有平台记录，查看这个产品的实际工作。</p></div><div>{data&&<small>读取于 {new Date(data.checked_at).toLocaleTimeString('zh-CN',{hour12:false})}</small>}<button onClick={()=>setRetry(v=>v+1)}>重新读取</button></div></header>
  {error?<p className="mpca-error" role="alert">{error}</p>:!data?<p role="status">正在核对产品关联记录…</p>:<><div className="mpca-scopes">{data.facets.map(f=><section key={f.kind} data-state={f.state}><div className="mpca-scope-title"><h4>{f.label}</h4><strong>{f.count===null?'—':f.count}<small>{f.count===null?(f.state==='restricted'?'权限受限':'待核查'):'份 / 条'}</small></strong></div>{f.state==='available'?<><div className="mpca-statuses">{Object.entries(f.statuses).map(([key,count])=><span key={key} data-alert={['held','open','investigating','evidence_changed','source_changed','fail'].includes(key)}>{labels[key]||key}<b>{count}</b></span>)}</div>{f.items.length?<ul aria-label={f.label+'关联记录'}>{f.items.map(i=><li key={i.id}><Link to={i.href}>{i.label}</Link><small data-alert={['held','open','investigating','evidence_changed','source_changed','fail'].includes(i.status)}>{labels[i.status]||i.status}</small></li>)}</ul>:<p>尚无这类登记记录</p>}<details><summary>统计范围</summary><p>{f.detail}</p></details></>:<p>{f.detail}</p>}{f.state!=='restricted'&&<Link className="mpca-workspace" to={workspaces[f.kind]}>打开原工作台</Link>}</section>)}</div><p className="mpca-basis">{data.basis}</p></>}
 </section>
}
