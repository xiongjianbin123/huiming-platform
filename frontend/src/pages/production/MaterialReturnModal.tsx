import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Checkbox, Input, Modal, Spin, Tag } from 'antd'
import client from '../../api/client'
import { allocationTotal, amountText, scaledAmount, issueError } from './issueAmounts'
import './MaterialIssueModal.css'
import './MaterialReturnModal.css'

type Stock = {id:number;物料编码:string;单位:string;仓库名称:string|null;仓库编码:string|null;库位:string|null;现有数量:string|null;可用库存:string|null;冻结数量:string|null}
type Receipt = {id:number;request_key:string;document_number:string;quantity:string;unit:string;evidence:string;occurred_at:string;actor:{id:number;username:string;name:string};allocations:{quantity:string;before:Stock;after:Stock}[];basis:string}
type Preview = {checked_at?:string;requisition:{领料单号:string|null;物料编码:string|null;物料名称:string|null};issue_receipt:{id:number;unit:string};gross_issued:string;returned:string;net_issued:string;request_key:string;expected_fingerprint:string;eligible:boolean;reasons:string[];basis:string;positions:{inventory_id:number;origin:Stock;current:Stock|null;issued_quantity:string;returned_quantity:string;returnable_quantity:string;errors:string[]}[];return_history:{total:number;items:Receipt[];has_earlier:boolean}}
type Body = {request_key:string;expected_fingerprint:string;document_number:string;evidence:string;frozen_confirmed:boolean;allocations:{inventory_id:number;quantity:string}[]}
const quantity = (value:unknown) => {const n=scaledAmount(value);return n===null?'待核实':amountText(n)}
const date = (value:string) => new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false})

function ReturnReceipt({value}:{value:Receipt}) {
  return <section className="material-issue-receipt"><header><h3>{value.document_number} · 退料回执 #{value.id}</h3><Tag color="warning">退入冻结库存</Tag></header><p>{date(value.occurred_at)} · {value.actor.name||value.actor.username}</p><strong>{quantity(value.quantity)} <small>{value.unit}</small></strong><p>收料依据：{value.evidence}</p>{value.allocations.map(a=><article key={a.before.id}><h4>{a.before.仓库名称||a.before.仓库编码} / {a.before.库位||'库位未登记'} · 原位置 #{a.before.id}</h4><p>本次退回 {quantity(a.quantity)} {value.unit}</p><p>现有库存 {quantity(a.before.现有数量)} → {quantity(a.after.现有数量)}</p><p>冻结库存 {quantity(a.before.冻结数量)} → {quantity(a.after.冻结数量)}</p><p>可用库存 {quantity(a.before.可用库存)} → {quantity(a.after.可用库存)}</p></article>)}<p className="material-issue-note">{value.basis}</p></section>
}

export default function MaterialReturnModal({id,onClose,onDone}:{id:number;onClose:()=>void;onDone:()=>void}) {
  const [preview,setPreview]=useState<Preview|null>(null)
  const [error,setError]=useState('')
  const [attempt,setAttempt]=useState(0)
  const [number,setNumber]=useState('')
  const [evidence,setEvidence]=useState('')
  const [values,setValues]=useState<Record<number,string>>({})
  const [confirmed,setConfirmed]=useState(false)
  const [pending,setPending]=useState(false)
  const [unknown,setUnknown]=useState(false)
  const [stale,setStale]=useState(false)
  const [reading,setReading]=useState(false)
  const [receipt,setReceipt]=useState<Receipt|null>(null)
  const body=useRef<Body|null>(null), active=useRef(true), busy=useRef(false)
  useEffect(()=>{active.current=true;return()=>{active.current=false}},[])
  useEffect(()=>{
    const controller=new AbortController()
    client.get<Preview>(`/api/material-requisitions/${id}/return-preview`,{signal:controller.signal,timeout:15000,quietConnectionErrors:true}).then(r=>{
      if(!controller.signal.aborted)setPreview(r.data)
    }).catch(e=>{if(!controller.signal.aborted)setError(issueError(e.response?.data?.detail,'原发料与退料依据未能读取，请重新核对'))})
    return()=>controller.abort()
  },[id,attempt])
  const refresh=()=>{
    if(pending||unknown)return
    if(receipt){setNumber('');setEvidence('');setValues({})}
    setPreview(null);setReceipt(null);setError('');setConfirmed(false);setStale(false);body.current=null;setAttempt(v=>v+1)
  }
  const selected=preview?.positions.filter(p=>(scaledAmount(values[p.inventory_id]||'')||0n)>0n)||[]
  const total=allocationTotal(Object.values(values))
  const valid=Boolean(preview?.eligible&&!stale&&number.trim()&&evidence.trim().length>=4&&confirmed&&total!==null&&total>0n&&selected.length&&selected.length<=100&&selected.every(p=>!p.errors.length&&(scaledAmount(values[p.inventory_id])??-1n)<=(scaledAmount(p.returnable_quantity)??-2n)))
  const accept=(value:Receipt)=>{setReceipt(value);setUnknown(false);setError('');onDone()}
  const submit=async(reuse=false)=>{
    if(busy.current)return
    const request=reuse?body.current:preview&&valid?{request_key:preview.request_key,expected_fingerprint:preview.expected_fingerprint,document_number:number.trim(),evidence:evidence.trim(),frozen_confirmed:confirmed,allocations:selected.map(p=>({inventory_id:p.inventory_id,quantity:amountText(scaledAmount(values[p.inventory_id])!)}))}:null
    if(!request)return
    body.current=request;busy.current=true;setPending(true);setError('')
    try{
      const r=await client.post<{receipt:Receipt;replayed:boolean}>(`/api/material-requisitions/${id}/return`,request)
      if(active.current)accept(r.data.receipt)
    }catch(e:unknown){
      if(!active.current)return
      const response=(e as {response?:{status?:number;data?:{detail?:unknown}}}).response
      const unsure=!response||(response.status??500)>=500
      setUnknown(unsure);setStale(!unsure)
      setError(unsure?'退料提交结果尚未确认。请先按原请求查询回执，未查到时可人工重试同一请求，不能更换数量或单号。':issueError(response?.data?.detail,'本次退料未完成，请重新核对。输入已保留。'))
    }finally{busy.current=false;if(active.current)setPending(false)}
  }
  const checkReceipt=async()=>{
    if(!body.current||reading||pending)return
    setReading(true)
    try{
      const r=await client.get<{receipt:Receipt|null}>(`/api/material-requisitions/${id}/return-receipt/${body.current.request_key}`,{timeout:15000,quietConnectionErrors:true})
      if(!active.current)return
      if(r.data.receipt)accept(r.data.receipt)
      else setError('尚未查到原请求回执，不能认定原请求已停止。仅可人工重试原请求；分配和单号保持锁定。')
    }catch{if(active.current)setError('原退料回执暂不可读取，请稍后再查询；没有自动重复退料')}
    finally{if(active.current)setReading(false)}
  }
  return <Modal open title="核对退料与冻结入账" width={980} footer={null} onCancel={onClose} closable={!pending&&!unknown} keyboard={!pending&&!unknown} maskClosable={false} className="material-issue-modal">
    <section className="material-issue material-return" aria-label="核对退料与冻结入账">
      <header><div><h2>{preview?.requisition.领料单号||`领料单 #${id}`}</h2><p>{preview?.requisition.物料编码} {preview?.requisition.物料名称}</p></div><Button onClick={refresh} disabled={pending||unknown}>{receipt?'查看当前退料情况':'重新核对'}</Button></header>
      {error&&<Alert type={unknown?'warning':'error'} title={unknown?'提交结果待确认':'当前退料需核对'} description={error}/>}
      {receipt?<ReturnReceipt value={receipt}/>:!preview&&!error?<div className="material-issue-loading"><Spin/><p>正在读取原发料与累计退料…</p></div>:preview&&<>
        <aside className="material-issue-basis"><p>{preview.basis}</p><small>原发料回执 #{preview.issue_receipt.id}{preview.checked_at?' · 读取于 '+date(preview.checked_at):''} · 仅按原分配位置核对，不猜测实际耗用或自动重开生产需求。</small></aside>
        <div className="material-issue-totals"><div><span>原发料数量</span><strong>{quantity(preview.gross_issued)}</strong></div><div><span>累计退料数量</span><strong>{quantity(preview.returned)}</strong></div><div><span>净领用数量</span><strong>{quantity(preview.net_issued)}</strong></div></div>
        {preview.reasons.length>0&&<Alert type="warning" title="当前不能退料" description={preview.reasons.join('；')}/>}
        <div className="material-issue-positions">{preview.positions.map(p=><article key={p.inventory_id}><div><h3>{p.origin.仓库名称||p.origin.仓库编码} / {p.origin.库位||'库位未登记'}</h3><p>原位置 #{p.inventory_id} · {p.origin.单位} · 原发 {quantity(p.issued_quantity)} / 已退 {quantity(p.returned_quantity)}</p><p>尚未退回 {quantity(p.returnable_quantity)} {p.origin.单位}，实际是否已耗用需核查。</p><p>本次读取：现有 {quantity(p.current?.现有数量)} / 冻结 {quantity(p.current?.冻结数量)} / 可用 {quantity(p.current?.可用库存)}</p>{p.errors.length>0&&<p className="material-issue-note">{p.errors.join('；')}</p>}</div><div className="material-issue-input"><Input aria-label={`原位置 ${p.inventory_id} 退料数量`} placeholder="本次实收退料数量" inputMode="decimal" value={values[p.inventory_id]||''} disabled={pending||unknown||!preview.eligible||p.errors.length>0} onChange={e=>{setValues(v=>({...v,[p.inventory_id]:e.target.value}));setConfirmed(false)}}/><small>本位置最多 {quantity(p.returnable_quantity)} {p.origin.单位}</small></div></article>)}</div>
        {preview.eligible&&<><div className="material-return-evidence"><label>独立退料单号<Input aria-label="独立退料单号" placeholder="填写实际退料单号" maxLength={80} value={number} disabled={pending||unknown} onChange={e=>{setNumber(e.target.value);setConfirmed(false)}}/></label><label>实物收料与处置依据<Input.TextArea aria-label="实物收料与处置依据" placeholder="实际收料凭据、数量核对与退料原因" maxLength={2000} rows={3} value={evidence} disabled={pending||unknown} onChange={e=>{setEvidence(e.target.value);setConfirmed(false)}}/></label></div><p className="material-return-total">本次退入冻结库存 <strong>{total===null?'输入待核实':amountText(total)}</strong> {preview.issue_receipt.unit}</p><Checkbox checked={confirmed} disabled={pending||unknown} onChange={e=>setConfirmed(e.target.checked)}>已核对实物收料、数量单位和原库位，确认退入冻结库存，可用库存保持不变</Checkbox></>}
        <div className="material-issue-actions">{unknown?<><Button onClick={checkReceipt} loading={reading} disabled={pending}>查询原退料回执</Button><Button onClick={()=>submit(true)} loading={pending} disabled={reading}>按原请求重试</Button></>:<Button type="primary" onClick={()=>submit()} loading={pending} disabled={!valid}>确认退入冻结库存</Button>}</div>
        <details className="material-issue-history"><summary>退料回执（{preview.return_history.total}）</summary>{preview.return_history.has_earlier&&<p>当前显示最近20项，全部履历参与累计数量核对，未忽略较早退料。</p>}{preview.return_history.items.length?preview.return_history.items.map(r=><ReturnReceipt key={r.id} value={r}/>):<p>尚无退料回执，未补造历史。</p>}</details>
      </>}
    </section>
  </Modal>
}
