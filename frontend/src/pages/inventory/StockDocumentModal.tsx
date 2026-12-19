import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Checkbox, Input, Modal, Select, Spin, Tag } from 'antd'
import client from '../../api/client'
import { allocationTotal, amountText, scaledAmount, issueError } from '../production/issueAmounts'
import MaterialIssueQuality from '../production/MaterialIssueQuality'
import type { QualityCheck } from '../production/MaterialIssueQuality'
import '../production/MaterialIssueModal.css'

import type { StockKind } from './stockDocumentConfig'
import { prefixes } from './stockDocumentConfig'
const names={purchase:'采购入库',finished:'成品入库',dispatch:'出库'}
const numberFields={purchase:'采购入库单号',finished:'成品入库单号',dispatch:'出库单号'}
type Source=Record<string,unknown>&{id:number}
type Receipt={id:number;request_key:string;quantity:string;unit:string;direction:number;evidence:string;basis:string;occurred_at:string;actor:{id:number;username:string;name:string};document_after:Source;quality:QualityCheck|null;allocations:{quantity:string;before:Source;after:Source}[]}
type Preview={document:Source;direction:number;quantity:string|null;document_fingerprint:string;expected_fingerprint:string;request_key:string;checked_at:string;positions:{source:Source;warehouse_key:string;issue_capacity:string|null;errors:string[]}[];quality:QualityCheck|null;receipt:Receipt|null;history:{total:number;has_earlier:boolean;items:{id:number;action:string;occurred_at:string;actor:{name:string;username:string}}[]};eligible:boolean;reasons:string[];basis:string}
type Body={request_key:string;expected_fingerprint:string;evidence:string;unit_confirmed:boolean;allocations:{inventory_id:number;quantity:string}[]}
const text=(v:unknown)=>v===null||v===undefined||v===''?'未登记':String(v)
const qty=(v:unknown)=>{const n=scaledAmount(v);return n===null?'待核实':amountText(n)}
const date=(v:string)=>new Date(v).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})
const actions:Record<string,string>={create:'建立草稿',edit:'修改草稿',audit:'审核原单',un_audit:'撤回审核',void:'作废保留',confirm:'确认库存'}

export default function StockDocumentModal({kind,id,onClose,onDone}:{kind:StockKind;id:number;onClose:()=>void;onDone:()=>void}){
  const path=`/api/${prefixes[kind]}/${id}`
  const [preview,setPreview]=useState<Preview|null>(null),[error,setError]=useState(''),[attempt,setAttempt]=useState(0)
  const [warehouse,setWarehouse]=useState<string|undefined>(),[values,setValues]=useState<Record<number,string>>({}),[evidence,setEvidence]=useState(''),[checked,setChecked]=useState(false)
  const [pending,setPending]=useState(false),[unknown,setUnknown]=useState(false),[stale,setStale]=useState(false),[receipt,setReceipt]=useState<Receipt|null>(null),[reading,setReading]=useState(false)
  const active=useRef(true),busy=useRef(false),locked=useRef<Body|null>(null)
  useEffect(()=>{active.current=true;return()=>{active.current=false}},[])
  useEffect(()=>{
    const controller=new AbortController()
    client.get<Preview>(path+'/stock-preview',{signal:controller.signal,timeout:15000,quietConnectionErrors:true}).then(r=>{
      if(controller.signal.aborted)return
      setPreview(r.data);setReceipt(r.data.receipt)
      const groups=[...new Set(r.data.positions.filter(p=>!p.errors.length).map(p=>p.warehouse_key))]
      setWarehouse(previous=>groups.length===1?groups[0]:previous&&groups.includes(previous)?previous:undefined)
    }).catch(e=>{if(!controller.signal.aborted)setError(issueError(e.response?.data?.detail,'原单与库存依据未能读取，请重新核对'))})
    return()=>controller.abort()
  },[path,attempt])
  const refresh=()=>{if(pending||unknown)return;setPreview(null);setReceipt(null);setError('');setChecked(false);setStale(false);locked.current=null;setAttempt(v=>v+1)}
  const groups=new Map<string,string>();preview?.positions.filter(p=>!p.errors.length).forEach(p=>groups.set(p.warehouse_key,text(p.source.仓库名称||p.source.仓库编码)))
  const positions=preview?.positions.filter(p=>p.warehouse_key===warehouse)||[]
  const selected=positions.filter(p=>(scaledAmount(values[p.source.id]||'')||0n)>0n)
  const total=allocationTotal(Object.values(values)),required=scaledAmount(preview?.quantity)
  const valid=!!preview?.eligible&&!stale&&checked&&evidence.trim().length>=4&&required!==null&&total===required&&selected.length>0&&selected.length<=100&&selected.every(p=>!p.errors.length&&(preview.direction===1||(scaledAmount(values[p.source.id])??-1n)<=(scaledAmount(p.issue_capacity)??-2n)))&&new Set(selected.map(p=>p.source.单位)).size===1
  const accept=(value:Receipt,history:Preview['history'])=>{setReceipt(value);setPreview(previous=>previous?{...previous,document:value.document_after,history}:null);setUnknown(false);setError('');onDone()}
  const submit=async(reuse=false)=>{
    if(busy.current)return
    const body=reuse?locked.current:preview&&valid?{request_key:preview.request_key,expected_fingerprint:preview.expected_fingerprint,evidence:evidence.trim(),unit_confirmed:checked,allocations:selected.map(p=>({inventory_id:p.source.id,quantity:amountText(scaledAmount(values[p.source.id])!)}))}:null
    if(!body)return
    locked.current=body;busy.current=true;setPending(true);setError('')
    try{const r=await client.post<{receipt:Receipt;replayed:boolean;history:Preview['history']}>(path+'/confirm',body);if(active.current)accept(r.data.receipt,r.data.history)}
    catch(e:unknown){if(!active.current)return;const r=(e as {response?:{status?:number;data?:{detail?:unknown}}}).response;const unsure=!r||(r.status??500)>=500;setUnknown(unsure);setStale(!unsure);setError(unsure?'确认结果尚未核实，请先查询原回执；只能人工重试同一请求，数量和依据保持锁定。':issueError(r?.data?.detail,'本次确认未完成，请重新核对，输入已保留。'))}
    finally{busy.current=false;if(active.current)setPending(false)}
  }
  const check=async()=>{
    if(pending||reading)return;setReading(true)
    try{const r=await client.get<{receipt:Receipt|null;history:Preview['history']}>(path+'/stock-receipt',{timeout:15000,quietConnectionErrors:true});if(!active.current)return;if(r.data.receipt)accept(r.data.receipt,r.data.history);else setError('尚未查到原回执，不能认定原请求已停止；仅可人工重试同一请求。')}
    catch{if(active.current)setError('回执暂不可读取，请稍后重试；没有自动重复入出库')}
    finally{if(active.current)setReading(false)}
  }
  return <Modal open title={names[kind]+' · 原单与确认回执'} width={980} footer={null} onCancel={onClose} closable={!pending&&!unknown} keyboard={!pending&&!unknown} maskClosable={false} className="material-issue-modal"><section className="material-issue">
    <header><div><h2>{text(preview?.document[numberFields[kind]])!=='未登记'?text(preview?.document[numberFields[kind]]):`原记录 #${id}`}</h2><p>{names[kind]} · 本行 #{id}</p></div><Button onClick={refresh} disabled={pending||unknown}>重新核对</Button></header>
    {error&&<Alert type={unknown?'warning':'error'} title={unknown?'提交结果待确认':'当前原单需核对'} description={error}/>}
    {!preview&&!error?<div className="material-issue-loading"><Spin/><p>正在核对原记录行、库存与履历…</p></div>:preview&&<>
      <aside className="material-issue-basis"><p>{preview.basis}</p><small>原状态 {text(preview.document.单据状态)} · {receipt?'回执发生于 '+date(receipt.occurred_at):'读取于 '+date(preview.checked_at)}</small></aside>
      <p>原单料号 {text(preview.document.物料编码||preview.document.产品编码)} · {text(preview.document.物料名称||preview.document.产品名称)}</p>
      {kind==='dispatch'&&<MaterialIssueQuality operation="出库" value={receipt?.quality||preview.quality||undefined} frozen={!!receipt} selectedIds={receipt?.allocations.map(a=>a.before.id)}/>}
      {receipt?<section className="material-issue-receipt"><header><h3>确认回执 #{receipt.id}</h3><Tag color="success">已有账面记录</Tag></header><p>{date(receipt.occurred_at)} · {receipt.actor.name||receipt.actor.username}</p><strong>{qty(receipt.quantity)} <small>{receipt.unit}</small></strong><p>核对依据：{receipt.evidence}</p>{receipt.allocations.map(a=><article key={a.before.id}><h4>{text(a.before.仓库名称||a.before.仓库编码)} / {text(a.before.库位)} · 原库存 #{a.before.id}</h4><p>本位置{receipt.direction===1?'入库':'出库'} {qty(a.quantity)} {receipt.unit}</p><p>现有 {qty(a.before.现有数量)} → {qty(a.after.现有数量)}</p><p>可用 {qty(a.before.可用库存)} → {qty(a.after.可用库存)}</p><p>冻结 {qty(a.before.冻结数量)} → {qty(a.after.冻结数量)}</p></article>)}<p className="material-issue-note">原单与回执保留，再次查询或原请求重试不会再次改变库存。</p></section>:!['草稿','已审核'].includes(text(preview.document.单据状态))?<section className="material-issue-receipt"><Tag>历史原记录</Tag><h3>原单状态 {text(preview.document.单据状态)}</h3><p>本行声明数量 {qty(preview.quantity)}；原料号 {text(preview.document.物料编码||preview.document.产品编码)}。</p><p>该记录没有平台确认回执，原库存变化待核实；没有补造库位或履历，不可改回草稿、删除或再次确认。</p></section>:<>
        {preview.reasons.length>0&&<Alert type="warning" title="当前不能确认库存" description={preview.reasons.join('；')}/>}
        <div className="material-issue-totals"><div><span>本行声明数量</span><strong>{qty(preview.quantity)}</strong></div><div><span>已分配合计</span><strong>{total===null?'输入待核实':amountText(total)}</strong></div><div><span>尚需分配</span><strong>{required===null||total===null?'待核实':amountText(required-total)}</strong></div></div>
        <label className="material-issue-warehouse">明确库存仓库<Select aria-label="选择确认仓库" value={warehouse} placeholder="选择原库存仓库" disabled={pending||unknown} options={[...groups].map(([value,label])=>({value,label}))} onChange={v=>{setWarehouse(v);setValues({});setChecked(false)}}/></label>
        <div className="material-issue-positions">{positions.map(p=><article key={p.source.id}><div><h3>{text(p.source.库位)} · 原库存 #{p.source.id}</h3><p>{text(p.source.仓库名称)} · 单位 {text(p.source.单位)}</p><p>本次读取：现有 {qty(p.source.现有数量)} / 可用 {qty(p.source.可用库存)} / 冻结 {qty(p.source.冻结数量)}</p>{preview.direction===-1&&<p>扣除冻结后可出上限 {qty(p.issue_capacity)}</p>}{p.errors.length>0&&<p className="material-issue-note">{p.errors.join('；')}</p>}</div><div className="material-issue-input"><Input aria-label={`库存 ${p.source.id} 确认数量`} placeholder="本位置确认数量" inputMode="decimal" value={values[p.source.id]||''} disabled={pending||unknown||p.errors.length>0} onChange={e=>{setValues(v=>({...v,[p.source.id]:e.target.value}));setChecked(false)}}/></div></article>)}</div>
        <label className="material-issue-warehouse">原单与库存核对依据<Input.TextArea aria-label="原单与库存核对依据" placeholder="实际凭据与本行数量、单位和位置的核对依据" value={evidence} maxLength={2000} rows={3} disabled={pending||unknown} onChange={e=>{setEvidence(e.target.value);setChecked(false)}}/></label><Checkbox checked={checked} disabled={pending||unknown} onChange={e=>setChecked(e.target.checked)}>已核对原记录行、数量单位与库存位置；此操作将改变ERP账面库存</Checkbox>
        <div className="material-issue-actions">{unknown?<><Button onClick={check} loading={reading} disabled={pending}>查询确认回执</Button><Button onClick={()=>submit(true)} loading={pending} disabled={reading}>按原请求重试</Button></>:<Button type="primary" onClick={()=>submit()} loading={pending} disabled={!valid}>确认{names[kind]}库存</Button>}</div>
      </>}
      <details className="material-issue-history"><summary>操作履历（{preview.history.total}）</summary>{preview.history.has_earlier&&<p>显示最近30次，完整履历仍保留并校验。</p>}{preview.history.items.length?preview.history.items.map(e=><div key={e.id}><b>{actions[e.action]||e.action}</b><span>{date(e.occurred_at)} · {e.actor.name||e.actor.username}</span></div>):<p>原导入记录尚无平台操作履历，未补造审核或确认。</p>}</details>
    </>}
  </section></Modal>
}
