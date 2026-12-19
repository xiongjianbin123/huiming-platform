import {useState} from 'react'
import {Alert,Button,Checkbox,Input,Select} from 'antd'
import client from '../../api/client'
import {newCreationKey} from './stockCreationJournal'
import {issueError} from '../production/issueAmounts'
import ShipmentPicker from './ShipmentPicker'
import type {Candidate,PackingPlan} from './shipmentTypes'
import ShipmentScanInput from './ShipmentScanInput'
import {appendScannedSerial} from './shipmentScan'

type Preview={expected_fingerprint:string;source:{recipient:string;order:{order_no:string};dispatch:{出库单号:string};stock_receipt:{quantity:string;unit:string};package:{document_reference:string}}}
export default function PackingEditor({orderId,dispatchId,busy,onPost,onCancel,initial,onStage}:{orderId?:number;dispatchId?:number;busy:boolean;onPost:(path:string,body:Record<string,unknown>,order:number)=>Promise<void>;onCancel:()=>void;initial?:PackingPlan;onStage?:(plan:PackingPlan)=>void}){
  const [mode,setMode]=useState<'initial'|'replacement'>(initial?.mode||'initial')
  const [chosen,setChosen]=useState<Candidate[]>(initial?[{id:initial.dispatch_link_id??initial.dispatch_id,dispatch_link_id:initial.dispatch_link_id,dispatch_id:initial.dispatch_id,order_id:initial.order_id,label:`原出库行 #${initial.dispatch_id}（待重新核对）`}]:[])
  const [packet,setPacket]=useState<Candidate[]>(initial?[{id:initial.package_id,label:`原资料包 #${initial.package_id}（待重新核对）`}]:[])
  const [serials,setSerials]=useState<Candidate[]>(initial?initial.items.map(i=>({id:i.serial,label:i.serial})):[])
  const [origins,setOrigins]=useState<Candidate[]>(initial?.mode==='replacement'?initial.items.map(i=>({id:i.authorization_id!,origin_box_id:i.origin_box_id!,origin_serial:i.origin_serial!,order_id:initial.order_id,label:`${i.origin_serial} / 原箱 #${i.origin_box_id}`})):[])
  const [mapping,setMapping]=useState<Record<string,string>>(initial?Object.fromEntries(initial.items.filter(i=>i.authorization_id).map(i=>[i.serial,String(i.authorization_id)])): {})
  const [box,setBox]=useState(initial?.box_number||''),[reference,setReference]=useState(initial?.reference||''),[evidence,setEvidence]=useState(initial?.evidence||''),[confirmed,setConfirmed]=useState(false)
  const [checked,setChecked]=useState<{key:string;value:Preview}|null>(null),[error,setError]=useState(''),[reading,setReading]=useState(false)
  const source=chosen[0],order=source?.order_id||origins[0]?.order_id||orderId
  const items=serials.map(s=>{const origin=origins.find(o=>String(o.id)===mapping[String(s.id)]);return {serial:String(s.id),origin_box_id:mode==='replacement'?origin?.origin_box_id??null:null,origin_serial:mode==='replacement'?origin?.origin_serial??null:null,authorization_id:mode==='replacement'&&origin?Number(origin.id):null}})
  const plan:PackingPlan={order_id:order||0,dispatch_id:source?.dispatch_id||0,dispatch_link_id:mode==='initial'?source?.dispatch_link_id||null:null,package_id:Number(packet[0]?.id)||0,box_number:box.trim(),mode,items,unit_confirmed:confirmed,reference:reference.trim(),evidence:evidence.trim()}
  const key=JSON.stringify(plan),preview=checked?.key===key?checked.value:null
  const complete=!!order&&!!source&&!!packet.length&&!!items.length&&box.trim().length>=2&&reference.trim().length>=4&&evidence.trim().length>=4&&confirmed&&(mode==='initial'||items.every(i=>i.authorization_id)&&new Set(items.map(i=>i.authorization_id)).size===items.length)
  const verify=async()=>{setError('');setReading(true);setChecked(null);try{const r=await client.post<Preview>('/api/shipments/preview',plan,{timeout:20000});setChecked({key,value:r.data})}catch(e){const err=e as {response?:{data?:{detail?:unknown}}};setError(issueError(err.response?.data?.detail,'原装箱依据暂不可核对，请保留输入后重试'))}finally{setReading(false)}}
  const changeMode=(v:'initial'|'replacement')=>{setMode(v);setChosen([]);setPacket([]);setSerials([]);setOrigins([]);setMapping({});setConfirmed(false);setChecked(null)}
  return <section className="ship-editor" aria-label="装箱登记"><header><div><h3>把出库原行与实际单件装进同一箱</h3><p>封箱前保留逐件清单，交接后保留完整履历。</p></div><Button onClick={onCancel} disabled={busy}>收起登记</Button></header>
    <label>交付类型<Select aria-label="交付类型" value={mode} disabled={busy} onChange={changeMode} options={[{value:'initial',label:'首次交付装箱'},{value:'replacement',label:'有原异常依据的补发'}]}/></label>
    {mode==='replacement'&&<ShipmentPicker key={`origin:${orderId||''}`} kind="authorization" label="原单件补发授权" multiple params={{order_id:orderId}} selected={origins} disabled={busy} onChange={v=>{setOrigins(v);setChosen([]);setPacket([]);setSerials([]);setMapping({});setConfirmed(false)}}/>}
    {(mode==='initial'||origins.length>0)&&<ShipmentPicker key={`dispatch:${mode}:${orderId||origins[0]?.order_id||''}`} kind="dispatch" label={mode==='replacement'?'补发的新出库回执':'已核对发货关联与出库回执'} params={{mode,order_id:orderId||origins[0]?.order_id,dispatch_id:mode==='initial'?dispatchId:undefined}} selected={chosen} disabled={busy} onChange={v=>{setChosen(v);setPacket([]);setSerials([]);setMapping({});setConfirmed(false)}}/>}
    {!!source&&<ShipmentPicker key={`packet:${order}`} kind="package" label="已核对客户交付资料包" params={{order_id:order}} selected={packet} disabled={busy} onChange={v=>{setPacket(v);setSerials([]);setMapping({});setConfirmed(false)}}/>}
    {!!packet.length&&<ShipmentPicker key={`serial:${packet[0].id}`} kind="serial" label="实际装箱序列号" multiple params={{order_id:order,package_id:Number(packet[0].id)}} selected={serials} disabled={busy} onChange={v=>{setSerials(v);setConfirmed(false);if(mode==='replacement'&&v.length===1&&origins.length===1)setMapping({[String(v[0].id)]:String(origins[0].id)})}}/>}
    {!!packet.length&&<ShipmentScanInput key={`scan:${order}:${packet[0].id}`} title="扫码装箱" purpose="pack" params={{order_id:order,package_id:Number(packet[0].id)}} disabled={busy||reading} onFound={r=>{if(!r.item)throw new Error('未取得具体单件');appendScannedSerial(serials.map(s=>String(s.id)),String(r.item.id));setSerials(v=>[...v,r.item!]);setConfirmed(false);setChecked(null);if(mode==='replacement'&&origins.length===1)setMapping(v=>({...v,[String(r.item!.id)]:String(origins[0].id)}))}}/>}
    {!!serials.length&&<p className="ship-scan-count" role="status">本次已核对 <strong>{serials.length}</strong> 件，保存前仍可逐件核对清单。</p>}
    {mode==='replacement'&&serials.map(s=><label key={s.id}>新序列号 {s.id} 对应的原交付单件<Select aria-label={`补发对应 ${s.id}`} value={mapping[String(s.id)]} disabled={busy} placeholder="明确选择原单件，不按型号猜对应" options={origins.map(o=>({value:String(o.id),label:o.label}))} onChange={v=>{setMapping(p=>({...p,[s.id]:v}));setConfirmed(false)}}/></label>)}
    <div className="ship-input-pair"><label>实际包装箱号<Input aria-label="实际包装箱号" value={box} maxLength={120} disabled={busy} onChange={e=>setBox(e.target.value)}/></label><label>装箱凭证编号<Input aria-label="装箱凭证编号" value={reference} maxLength={160} disabled={busy} onChange={e=>setReference(e.target.value)}/></label></div><label>装箱与逐件核对依据<Input.TextArea aria-label="装箱与逐件核对依据" value={evidence} maxLength={4000} rows={3} disabled={busy} onChange={e=>setEvidence(e.target.value)}/></label>
    <Checkbox checked={confirmed} disabled={busy} onChange={e=>setConfirmed(e.target.checked)}>已核对实物条码、客户、逐件补发对应（如有），并确认一件产品对应一个原计数单位。</Checkbox>
    {error&&<Alert type="error" title="原输入已保留" description={error}/>}
    <Button disabled={!complete||busy||reading} loading={reading} onClick={()=>void verify()}>核对当前装箱依据</Button>
    {preview&&<section className="ship-preview" aria-label="当前装箱依据"><h4>{preview.source.order.order_no} / {preview.source.dispatch.出库单号}</h4><p>{preview.source.recipient} · {items.length} 件 · 原出库回执 {preview.source.stock_receipt.quantity} {preview.source.stock_receipt.unit}</p><p>{preview.source.package.document_reference}</p><ul>{items.map(i=><li key={i.serial}>{i.serial}{i.origin_serial?` 替换 ${i.origin_serial}（原箱 #${i.origin_box_id}）`:''}</li>)}</ul><small>本次只登记实物装箱，不再扣减库存。仍需另一位有效管理员独立核对封箱。</small><Button type="primary" disabled={busy} loading={busy} onClick={()=>{setError('');if(onStage){onStage(plan);return}void onPost('/api/shipments',{...plan,request_key:newCreationKey(),expected_fingerprint:preview.expected_fingerprint},plan.order_id).catch(e=>setError(e.message))}}>{onStage?'加入待提交箱':'保存装箱登记'}</Button></section>}
  </section>
}
