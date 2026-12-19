import {useCallback,useEffect,useRef,useState} from 'react'
import {Link,useSearchParams} from 'react-router-dom'
import {manufacturingApi} from '../../api/manufacturing'
import type {Catalog} from '../../api/manufacturing'
import type {ReplayEntry,ReplayResult} from './timelineTypes'
import {submissionError} from './recordUtils'
import './TimelineWorkbench.css'

const kinds:Record<string,string>={archive:'档案',route:'工艺绑定',order:'订单关联',material:'物料关联',assembly:'装配关系',process:'工序',inspection:'检验',note:'补充记录',issue:'质量异常',laboratory:'实验室',first_article:'首件范围',rework:'返工',release:'放行决定',hold:'批次隔离'}
const states:Record<string,string>={recording:'记录中',held:'待处置',reviewed:'复核完成'}
const values:Record<string,string>={individual:'逐件',sampling:'抽样',type:'型式',research:'研发',manual:'人工登记',laboratory:'实验室登记',rework:'返工登记',supplemental:'补充检验',route:'原路线',not_linked:'未关联校准',linked:'已关联校准',reviewed_after_inspection:'校准核对晚于测量'}
const time=(value:string|null)=>{if(!value)return '待核查';const d=new Date(value);return Number.isNaN(d.getTime())?'待核查':d.toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})}
const stamp=(row:ReplayEntry,mode:string)=>mode==='recorded'?time(row.recorded_at):row.precision==='instant'?time(row.occurred_at):row.precision==='day'?row.occurred_at+' / 仅日期':'发生时间待核查'
const offsetOf=(value:string|null)=>{const n=Number(value||0);return Number.isInteger(n)&&n>=0&&n<=50000?n:0}

export default function TimelineWorkbench({catalog,refreshKey=0}:{catalog:Catalog;refreshKey?:number}){
  const [params,setParams]=useSearchParams();const serial=params.get('timeline_serial')||'',mode=params.get('timeline_mode')==='actual'?'actual':'recorded',kind=params.get('timeline_kind')||'',cursor=params.get('timeline_cursor')||'',offset=offsetOf(params.get('timeline_offset'))
  const [result,setResult]=useState<ReplayResult|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[playing,setPlaying]=useState(false);const epoch=useRef(0),latestParams=useRef(params)
  useEffect(()=>{latestParams.current=params},[params])
  const go=useCallback((changes:Record<string,string>)=>{const p=new URLSearchParams(latestParams.current);p.set('section','timeline');Object.entries(changes).forEach(([key,value])=>value?p.set(key,value):p.delete(key));latestParams.current=p;setParams(p)},[setParams])
  const load=useCallback(async()=>{const n=++epoch.current;setBusy(true);setError('');setResult(null)
    if(!serial){setBusy(false);return}
    try{const r=await manufacturingApi.timeline(serial,mode,kind,offset,cursor);if(n===epoch.current)setResult(r.data)}catch(cause){if(n===epoch.current){setPlaying(false);setError(submissionError(cause,'过程回放暂不可读取，请核对序列号与记录范围后重试。'))}}finally{if(n===epoch.current)setBusy(false)}
  },[serial,mode,kind,offset,cursor])
  const cancel=useCallback(()=>{++epoch.current},[])
  useEffect(()=>{void load();return cancel},[load,cancel,refreshKey])
  const selected=result?.items.find(i=>i.key===result.selected_key)||null
  useEffect(()=>{if(!playing||busy||!selected)return;if(!selected.next_key){setPlaying(false);return}const timer=setTimeout(()=>go({timeline_cursor:selected.next_key!,timeline_offset:''}),3000);return()=>clearTimeout(timer)},[playing,busy,selected,go])
  useEffect(()=>{if(selected&&cursor)document.getElementById(window.matchMedia('(max-width:900px)').matches?'replay-detail':'replay-'+selected.key)?.scrollIntoView({block:'nearest'})},[selected,cursor])
  const stopGo=(changes:Record<string,string>)=>{setPlaying(false);go(changes)}
  const product=catalog.products.find(p=>p.id===result?.unit.product_id)
  const submit=(event:React.FormEvent<HTMLFormElement>)=>{event.preventDefault();const s=String(new FormData(event.currentTarget).get('serial')||'').trim();setPlaying(false);if(s===serial&&!cursor&&offset===0)void load();else go({timeline_serial:s,timeline_cursor:'',timeline_offset:''})}
  return <div className="mf-replay">
    <section className="mr-entry"><h2>沿原始记录，回看这台产品。</h2><p>从工序、测量和装配关联，查到当次依据与核验动作。</p><form onSubmit={submit}><label><span>产品序列号</span><input key={serial} name="serial" defaultValue={serial} maxLength={100} required placeholder="输入实际产品序列号" /></label><button className="mf-primary" disabled={busy}>打开回放</button></form></section>
    {!serial&&<section className="mr-empty"><h3>先选择一份产品档案</h3><p>输入序列号，或从产品追溯进入回放。尚未登记的作业和现场状态不会自动补齐。</p><Link to="/manufacturing?section=trace">查看产品档案</Link></section>}
    {error&&<p className="mf-source-warning" role="alert">{error} <button onClick={()=>void load()}>重新读取回放</button></p>}
    {busy&&<p role="status">正在核对单件关联与原时间记录…</p>}
    {result&&<>
      <header className="mr-unit"><div><h2>{result.unit.id}</h2><p>{product?.name||result.unit.product_id} / {result.unit.lot}</p></div><span>当前档案状态：{states[result.unit.status]||result.unit.status}</span><Link to={'/manufacturing?section=trace&serial='+encodeURIComponent(result.unit.id)}>回到产品档案</Link><button onClick={()=>{setPlaying(false);void load()}}>重新读取</button></header>
      <div className="mr-controls"><label>回放顺序<select value={mode} onChange={e=>stopGo({timeline_mode:e.target.value==='recorded'?'':e.target.value,timeline_cursor:'',timeline_offset:''})}><option value="recorded">登记顺序</option><option value="actual">实际发生时间</option></select></label><label>证据类型<select value={kind} onChange={e=>stopGo({timeline_kind:e.target.value,timeline_cursor:'',timeline_offset:''})}><option value="">全部可读取证据</option>{Object.entries(kinds).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label><div className="mr-play"><button disabled={!selected?.previous_key} onClick={()=>stopGo({timeline_cursor:selected!.previous_key!,timeline_offset:''})}>上一条</button><button className="mf-primary" disabled={!selected||!selected.next_key&&!playing} onClick={()=>setPlaying(v=>!v)}>{playing?'暂停回放':'开始逐条回放'}</button><button disabled={!selected?.next_key} onClick={()=>stopGo({timeline_cursor:selected!.next_key!,timeline_offset:''})}>下一条</button></div></div>
      <p className="mr-order-note">{mode==='recorded'?'按原登记时间浏览证据；同一时刻的排列仅用于浏览，不推断业务先后。':'实际时间先按北京日期分组；仅有日期的记录不排列日内先后。缺少发生时间的记录集中在待核对组。'} 回放不重建未记录的设备状态或历史放行有效性。</p>
      {result.partial&&<section className="mf-source-warning" role="alert"><strong>关联证据不完整，浏览累计暂停统计。</strong>{result.problems.map((p,i)=><p key={i}>{kinds[p.kind]} {p.key||''}：{p.reason}</p>)}</section>}
      <div className="mr-layout"><section className="mr-list" aria-label="全过程证据时间轴"><header><h3>{kind?kinds[kind]:'证据时间轴'}</h3><small>{result.total} 条可读取证据 / 当前页 {result.items.length} 条</small></header><ol>{result.items.map((entry,index)=>{
        const group=mode==='actual'?(entry.precision==='day'?'仅日期 / '+entry.occurred_at:entry.precision==='instant'?'实际发生 / '+new Date(entry.occurred_at!).toLocaleDateString('zh-CN',{timeZone:'Asia/Shanghai'}):'发生时间待核对'):''
        const previous=result.items[index-1];const previousGroup=previous?(previous.precision==='day'?'仅日期 / '+previous.occurred_at:previous.precision==='instant'?'实际发生 / '+new Date(previous.occurred_at!).toLocaleDateString('zh-CN',{timeZone:'Asia/Shanghai'}):'发生时间待核对'):''
        return <li key={entry.key} id={'replay-'+entry.key} data-result={entry.result} className={entry.key===selected?.key?'selected':''}>{mode==='actual'&&group!==previousGroup&&<h4>{group}</h4>}<button aria-current={entry.key===selected?.key?'step':undefined} onClick={()=>stopGo({timeline_cursor:entry.key,timeline_offset:''})}><span className="mr-position">{entry.sequence}</span><span><small>{kinds[entry.kind]} / {stamp(entry,mode)}</small><strong>{entry.title}</strong><em>{entry.result==='fail'?'原不合格记录':entry.result==='pass'?'原通过记录':entry.problems.length?'证据待核查':entry.precision==='unknown'?'发生时间待核查':entry.actor||'原登记证据'}</em></span></button></li>
      })}</ol>{!result.items.length&&<p>当前范围没有可读取证据，请调整类型或返回第一页。</p>}
        {(result.offset>0||result.has_more)&&<nav aria-label="回放证据分页"><button disabled={!result.offset} onClick={()=>stopGo({timeline_offset:String(Math.max(0,result.offset-result.limit)),timeline_cursor:''})}>上一页</button><span>第 {Math.floor(result.offset/result.limit)+1} 页</span><button disabled={!result.has_more||result.offset+result.limit>50000} onClick={()=>stopGo({timeline_offset:String(result.offset+result.limit),timeline_cursor:''})}>下一页</button></nav>}
      </section><aside id="replay-detail" className="mr-detail" aria-label="所选原始证据">{selected?<>
        <header><small>{kinds[selected.kind]} / {selected.key}</small><h2>{selected.title}</h2><p>{selected.relation}</p></header>
        <dl className="mr-clock"><div><dt>实际发生</dt><dd>{selected.precision==='instant'?time(selected.occurred_at):selected.precision==='day'?selected.occurred_at+'（仅日期）':'未登记或待核查'}</dd></div><div><dt>原登记时间</dt><dd>{time(selected.recorded_at)}</dd></div><div><dt>登记人员</dt><dd>{selected.actor||'原记录未包含'}</dd></div></dl>
        {selected.result&&<p className={'mr-result '+(selected.result==='fail'?'failed':'passed')}>{selected.result==='fail'?'当次不合格':'当次通过'}，原结果保留；后续复测与核验分别查看。</p>}
        {selected.problems.map(p=><p className="mf-source-warning" key={p}>{p}</p>)}
        {selected.evidence&&<section className="mr-evidence"><h3>当次依据</h3><p>{selected.evidence}</p></section>}
        <dl className="mr-facts">{selected.facts.map((f,i)=><div key={i}><dt>{f.label}</dt><dd>{values[f.value]||f.value}</dd></div>)}</dl>
        {selected.browse_evidence&&<section className="mr-browse"><h3>登记浏览累计</h3><p>截至当前所选证据：工序 {selected.browse_evidence.process||0} 条 / 单件原检验 {selected.browse_evidence.inspection||0} 条 / 原失败 {selected.browse_evidence.fail||0} 条 / 原通过 {selected.browse_evidence.pass||0} 条。</p><small>按全部登记证据计算，不是产量、良率或历史放行状态。当前筛选不会抹去其他已见证据。</small></section>}
        <div className="mr-links"><Link className="mf-primary" to={selected.href}>打开原始记录</Link>{selected.links.map((link,i)=><Link key={i} to={link.href}>{link.label}</Link>)}</div>
      </>:<p>选择一条证据，查看原时间、依据和设备位置。</p>}</aside></div>
      <details className="mr-coverage"><summary>查看回放范围与缺失说明</summary><div>{result.scopes.map(s=><span key={s.kind}>{s.label}：{s.records} 条可读取证据{s.state==='incomplete'?' / 不完整':''}</span>)}</div><p>{result.basis}</p><small>读取于 {time(result.checked_at)}。本页仅呈现关联登记；完整现场过程仍需实际接口和正式业务记录。</small></details>
    </>}
  </div>
}
