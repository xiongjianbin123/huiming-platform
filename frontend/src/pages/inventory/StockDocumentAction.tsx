import { useEffect,useRef,useState } from 'react'
import { Alert,Button,Form,Input,Modal,Spin } from 'antd'
import client from '../../api/client'
import { getUser } from '../../api/wmsAuthStorage'
import { journalKey,readCreation,saveCreation,clearCreation,newCreationKey } from './stockCreationJournal'
import type { PendingCreation } from './stockCreationJournal'
import { issueError } from '../production/issueAmounts'
import type { StockKind } from './stockDocumentConfig'
import { prefixes } from './stockDocumentConfig'
import '../production/MaterialIssueModal.css'
import './StockDocumentAction.css'

export type DocumentAction='create'|'edit'|'audit'|'un_audit'|'void'
const labels:Record<DocumentAction,string>={create:'建立原单草稿',edit:'修改原单草稿',audit:'审核原记录行',un_audit:'撤回原单审核',void:'作废并保留原单'}
const fields:Record<StockKind,string[]>={purchase:['采购入库单号','物料编码','物料名称','规格型号','收货数量','合格数量','不合格数量','采购单号'],finished:['成品入库单号','生产订单号','产品编码','产品名称','规格型号','入库数量','合格数量','不合格数量','仓库编码','仓库名称','库位','备注'],dispatch:['出库单号','客户名称','物料编码','物料名称','规格型号','出库数量','仓库编码','仓库名称','库位','关联预测单号','备注']}
type CreationResult={creation:{document_id:number;document_created:Record<string,unknown>;occurred_at:string};document_current:Record<string,unknown>;history:{total:number}}
type Info={document:Record<string,unknown>;document_fingerprint:string;history:{total:number};quantity:string|null;receipt:unknown|null}
export default function StockDocumentAction({kind,action,id,onClose,onDone}:{kind:StockKind;action:DocumentAction;id?:number;onClose:()=>void;onDone:()=>void}){
  const [form]=Form.useForm(),[info,setInfo]=useState<Info|null>(null),[attempt,setAttempt]=useState(0),[error,setError]=useState(''),[pending,setPending]=useState(false),[stale,setStale]=useState(false)
  const [creation,setCreation]=useState<PendingCreation|null>(null),[creationResult,setCreationResult]=useState<CreationResult|null>(null),[journalError,setJournalError]=useState('')
  const userId=useRef(getUser()?.id),creationRef=useRef<PendingCreation|null>(null)
  const active=useRef(true),busy=useRef(false),initialized=useRef(false),dirty=useRef(new Set<string>())
  useEffect(()=>{active.current=true;return()=>{active.current=false}},[])
  useEffect(()=>{
    if(action!=='create')return
    try{
      const saved=readCreation(localStorage,journalKey(userId.current!,kind))
      if(saved){creationRef.current=saved;setCreation(saved);form.setFieldsValue(saved.fields);setStale(true);setError('上次创建结果仍需核对。已保留原输入，请查询创建结果；也可以人工重试原请求。')}
    }catch{setJournalError('待核对请求无法读取，暂不提交新的草稿。请保留本地记录并联系维护人员。')}
  },[action,kind,form])
  useEffect(()=>{
    if(action==='create'||id===undefined)return
    const controller=new AbortController()
    client.get<Info>(`/api/${prefixes[kind]}/${id}/stock-preview`,{signal:controller.signal,timeout:15000,quietConnectionErrors:true}).then(r=>{
      if(controller.signal.aborted)return
      setInfo(r.data)
      if(action==='edit'&&!initialized.current){form.setFields(fields[kind].map(key=>({name:key,value:r.data.document[key]??undefined,touched:false})));initialized.current=true}
    }).catch(e=>{if(!controller.signal.aborted)setError(issueError(e.response?.data?.detail,'原单版本未能读取，请重新核对'))})
    return()=>controller.abort()
  },[kind,id,action,attempt,form])
  const reload=()=>{if(pending)return;setInfo(null);setError('');setStale(false);setAttempt(v=>v+1)}
  const submit=async()=>{
    if(busy.current||journalError||creation||stale||(action!=='create'&&!info))return
    if(action==='edit'&&!dirty.current.size){setError('请先修改需要保存的字段，原记录保持。');return}
    let body:Record<string,unknown>={expected_fingerprint:info?.document_fingerprint}
    if(action==='create'||action==='edit'){
      const values=await form.validateFields().catch(()=>null)
      if(!values)return
      body=Object.fromEntries(fields[kind].filter(key=>action==='create'||dirty.current.has(key)).map(key=>[key,values[key]===undefined||values[key]===null||values[key]===''?null:String(values[key])]))
      if(action==='edit')body.expected_fingerprint=info!.document_fingerprint
      else body.单据状态='草稿'
    }
    if(action==='create'){
      try{
        if(getUser()?.id!==userId.current)throw new Error('登录账号已变化，请重新打开表单')
        const pending={request_key:newCreationKey(),fields:body as Record<string,string|null>}
        saveCreation(localStorage,journalKey(userId.current!,kind),pending)
        creationRef.current=pending;setCreation(pending)
      }catch(e){setJournalError(e instanceof Error?e.message:'创建请求未能保存，未提交');return}
    }
    busy.current=true;setPending(true);setError('')
    try{
      const path=`/api/${prefixes[kind]}/${id??''}`
      if(action==='create'){await client.post(`/api/${prefixes[kind]}/`,{...creationRef.current!.fields,request_key:creationRef.current!.request_key},{timeout:15000});clearCreation(localStorage,journalKey(userId.current!,kind),creationRef.current!.request_key)}
      else if(action==='edit')await client.put(path,body)
      else if(action==='void')await client.delete(path,{data:body})
      else await client.post(path+'/'+(action==='un_audit'?'un-audit':'audit'),body)
      if(active.current){onDone();onClose()}
    }catch(e:unknown){
      if(!active.current)return
      const r=(e as {response?:{status?:number;data?:{detail?:unknown}}}).response
      if(action==='create'&&r?.status===422){
        try{clearCreation(localStorage,journalKey(userId.current!,kind),creationRef.current!.request_key);creationRef.current=null;setCreation(null);setStale(false)}catch{setJournalError('请求记录未能清除，请保留并核对')}
        setError(issueError(r.data?.detail,'输入未通过校验，请修改后再提交'));return
      }
      setStale(true);setError(!r||(r.status??500)>=500?'提交结果尚未确认，请查询原记录及履历再决定后续操作；没有自动重试。':issueError(r.data?.detail,'操作未完成，请重新读取原单'))
    }finally{busy.current=false;if(active.current)setPending(false)}
  }
  const recoverCreation=async(retry=false)=>{
    if(busy.current||!creationRef.current)return
    busy.current=true;setPending(true);setError('')
    try{
      if(getUser()?.id!==userId.current)throw new Error('登录账号已变化，请重新打开表单')
      const saved=creationRef.current,key=journalKey(userId.current!,kind)
      const stored=readCreation(localStorage,key)
      if(stored&&JSON.stringify(stored)!==JSON.stringify(saved))throw new Error('本地原请求已变化，请重新打开表单核对')
      if(retry)await client.post(`/api/${prefixes[kind]}/`,{...saved.fields,request_key:saved.request_key},{timeout:15000,quietConnectionErrors:true})
      const response=await client.get<CreationResult>(`/api/${prefixes[kind]}/creation-requests/${saved.request_key}`,{timeout:15000,quietConnectionErrors:true})
      clearCreation(localStorage,key,saved.request_key)
      if(active.current){setCreationResult(response.data);setJournalError('');setStale(false);onDone()}
    }catch(e:unknown){
      if(active.current){const r=(e as {response?:{status?:number;data?:{detail?:unknown}}}).response;
        if(retry&&r?.status===422){
          try{clearCreation(localStorage,journalKey(userId.current!,kind),creationRef.current!.request_key);creationRef.current=null;setCreation(null);setStale(false);setError(issueError(r.data?.detail,'输入未通过校验，请修改后提交'));return}catch{setJournalError('请求记录未能清除，请保留并核对')}
        }
        setError(issueError(r?.data?.detail,e instanceof Error?e.message:'创建结果仍需核对，请稍后查询'));setStale(true)}
    }finally{busy.current=false;if(active.current)setPending(false)}
  }
  const allowed=action==='create'||!!info&&!info.receipt&&info.document.单据状态===(action==='un_audit'?'已审核':'草稿')
  return <Modal open title={labels[action]} footer={null} width={720} onCancel={()=>{if(!pending)onClose()}} keyboard={!pending} closable={!pending} maskClosable={false} className="material-issue-modal"><section className="material-issue">
    {journalError&&<Alert type="error" title="创建请求需要核对" description={journalError}/>}
    {error&&<Alert type="warning" title="操作需要核对" description={error}/>}
    {creationResult?<aside className="material-issue-basis"><strong>已找到原创建记录 #{creationResult.creation.document_id}</strong><p>当前状态 {String(creationResult.document_current.单据状态)} · 创建时间 {creationResult.creation.occurred_at}</p><p>原创建单号 {String(creationResult.creation.document_created[fields[kind][0]])} · {kind==='finished'?'产品':'物料'} {String(creationResult.creation.document_created[kind==='finished'?'产品编码':'物料编码']??'未填写')}</p><p>原创建数量 {String(creationResult.creation.document_created[kind==='dispatch'?'出库数量':'合格数量']??'未填写')} · 已有 {creationResult.history.total} 次平台操作</p><p>原草稿与创建履历均已核对，库存没有因创建而改变。</p><Button type="primary" onClick={onClose}>返回目录</Button></aside>:action!=='create'&&!info&&!error?<div className="material-issue-loading"><Spin/><p>正在读取原单版本…</p></div>:<>
      {info&&<aside className="material-issue-basis"><p>原记录 #{id} · 状态 {String(info.document.单据状态??'未登记')} · 已有 {info.history.total} 次平台操作</p><small>审核、撤回和作废仅改变原单状态，库存确认需另行核对分配和回执。</small></aside>}
      {(action==='create'||action==='edit')?<Form form={form} layout="vertical" className="stock-document-form" onValuesChange={changed=>Object.keys(changed).forEach(key=>dirty.current.add(key))} onFinish={()=>void submit()}><div>{fields[kind].map((field,index)=><Form.Item key={field} name={field} label={field} rules={index===0?[{required:true,message:'请填写实际业务单号'}]:[]}><Input inputMode={field.includes('数量')?'decimal':'text'} disabled={pending||!!creation||!!journalError} placeholder={field.includes('数量')?'原单明确数量，最多4位小数':undefined}/></Form.Item>)}</div></Form>:<p>{action==='void'?'此操作保留原记录和操作履历，不删除或回滚库存。':action==='un_audit'?'撤回后回到草稿，可核对字段后重新审核；已有库存回执的原单不可撤回。':'审核原单本行声明数量；不等于实物验收、质量放行或库存确认。'}</p>}
      {creation&&<aside className="material-issue-basis"><p>待核对创建请求 · {creation.request_key}</p><small>输入已冻结并保存在本浏览器；重新打开会继续核对此请求。查询只读取结果，人工重试沿用原内容和原编号。</small><div className="material-issue-actions"><Button onClick={()=>void recoverCreation()} disabled={pending}>查询创建结果</Button><Button onClick={()=>void recoverCreation(true)} disabled={pending||!!journalError}>重试原创建请求</Button></div></aside>}
      <div className="material-issue-actions"><Button onClick={reload} disabled={pending||action==='create'}>重新核对原单</Button><Button type="primary" aria-label={labels[action]} aria-busy={pending} danger={action==='void'} onClick={()=>void submit()} loading={pending} disabled={stale||!allowed||!!creation||!!journalError}>{labels[action]}</Button></div>
    </>}
  </section></Modal>
}
