import {useEffect,useState} from 'react'
import client from '../../api/client'

type Runtime={observed_at:number;agent:{installed:boolean|null;enabled:boolean|null;loaded:boolean|null;monitor_ready:boolean;error:string|null};monitor_ready:boolean;services:{name:string;port:number;state:string}[];scope:string;power_boundary:string}
const names:Record<string,string>={api:'业务后台',platform:'汇铭智造平台',factory:'三维生产基地'}
export default function LocalServicesPanel(){
 const [revision,setRevision]=useState(0),[read,setRead]=useState<{revision:number;value?:Runtime;error?:string}|null>(null)
 const current=read?.revision===revision?read:null
 useEffect(()=>{
  let live=true,timer:ReturnType<typeof setTimeout>|undefined,controller:AbortController|undefined
  const load=async()=>{
   clearTimeout(timer);controller?.abort();if(!live||document.hidden)return
   const c=new AbortController();controller=c;setRead(null)
   try{const r=await client.get<Runtime>('/api/manufacturing/recovery/services',{signal:c.signal,timeout:15000,quietConnectionErrors:true});if(live&&!c.signal.aborted)setRead({revision,value:r.data})}
   catch{if(live&&!c.signal.aborted)setRead({revision,error:'当前后台状态未能读取，旧状态已隐藏。请刷新核对。'})}
   finally{if(live&&!c.signal.aborted&&!document.hidden)timer=setTimeout(()=>void load(),30000)}
  }
  const resume=()=>{if(document.hidden){controller?.abort();clearTimeout(timer);setRead(null)}else void load()}
  void load();document.addEventListener('visibilitychange',resume);window.addEventListener('online',resume)
  return()=>{live=false;controller?.abort();clearTimeout(timer);document.removeEventListener('visibilitychange',resume);window.removeEventListener('online',resume)}
 },[revision])
 const data=current?.value
 const healthy=!!data&&data.agent.installed&&data.agent.enabled&&data.agent.loaded&&data.monitor_ready&&data.services.every(v=>v.state==='ready')
 return <section className="mf-panel mf-local-services" aria-label="Mac后台持续运行"><header><div><h2>Mac 后台持续运行</h2><p>登录自动启动，监测与应用分层恢复。</p></div><button onClick={()=>setRevision(v=>v+1)}>刷新运行状态</button></header>
  {!current?<p role="status">正在核对当前服务、监听和后台任务…</p>:current.error?<p role="alert" className="mf-error">{current.error}</p>:data&&<div><p><span className={'mf-badge '+(healthy?'neutral':'warning')}>{healthy?'自启与服务均已核实':'当前运行状态待核查'}</span><small>核对于 {new Date(data.observed_at*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})}</small></p><dl><div><dt>登录后自动启动</dt><dd>{data.agent.installed===false?'未配置':data.agent.enabled===true?'已启用':data.agent.enabled===false?'登录自启已停用':'待核查'}</dd></div><div><dt>macOS 后台任务</dt><dd>{data.agent.loaded===true?'已加载':data.agent.loaded===false?'当前未加载':'待核查'}</dd></div><div><dt>服务监测</dt><dd>{data.monitor_ready?'身份与当前心跳通过':'尚未通过核对'}</dd></div></dl><ul>{data.services.map(v=><li key={v.name}><strong>{names[v.name]||v.name}</strong><span>端口 {v.port}</span><span className={v.state==='ready'?'':'mf-source-warning'}>{v.state==='ready'?'运行与监听已核实':v.state==='stopped'?'当前未运行':'状态待核查'}</span></li>)}</ul>{data.agent.error&&<p role="alert" className="mf-source-warning">{data.agent.error}</p>}<p>{data.power_boundary} 当前页可见时每30秒重读；手动“停止平台”会暂停至下次启动或登录。</p></div>}
 </section>
}
