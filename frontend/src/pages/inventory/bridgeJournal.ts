export type PendingBridge={kind:'create'|'action';path:string;body:Record<string,unknown>;request_key:string;user_id:number}
const uuid=/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i
const key=(id:number)=>`hm-stock-bridge:${id}`
export function bridgePending(id:number|undefined,store:Pick<Storage,'getItem'>=localStorage):PendingBridge|null{
  if(!Number.isSafeInteger(id)||!id||id<1)throw new Error('当前登录身份待核对')
  const raw=store.getItem(key(id))
  if(raw===null)return null
  const value=JSON.parse(raw) as PendingBridge
  if(!value||value.user_id!==id||!uuid.test(value.request_key)||!value.body||value.body.request_key!==value.request_key||typeof value.body.expected_fingerprint!=='string'||!/^[a-f0-9]{64}$/.test(value.body.expected_fingerprint))throw new Error('待核对库存联动请求未能读取')
  if(!((value.kind==='create'&&value.path==='/api/stock-bridge')||(value.kind==='action'&&/^\/api\/stock-bridge\/[1-9]\d*\/review$/.test(value.path))))throw new Error('原请求类型或路径待核对')
  const b=value.body
  if(typeof b.evidence!=='string'||b.evidence.trim().length<8)throw new Error('原请求依据不能读取')
  if(value.kind==='create'){
    if(!['mapping','reconcile'].includes(String(b.kind))||!Array.isArray(b.erp_ids)||!b.erp_ids.length||b.erp_ids.some(i=>!Number.isSafeInteger(i)||i<1)||new Set(b.erp_ids).size!==b.erp_ids.length||!Number.isSafeInteger(b.wms_id)||Number(b.wms_id)<1||b.confirmed!==true||(b.kind==='reconcile'?(!Number.isSafeInteger(b.mapping_id)||Number(b.mapping_id)<1):b.mapping_id!==null))throw new Error('原库存范围不能读取')
  }else if(!['approve','reject'].includes(String(b.action)))throw new Error('原核对动作不能读取')
  return value
}
export function saveBridge(value:PendingBridge,currentUserId:number|undefined,store:Pick<Storage,'getItem'|'setItem'>=localStorage){
  const prior=bridgePending(currentUserId,store)
  if(prior&&JSON.stringify(prior)!==JSON.stringify(value))throw new Error('已有待核对的库存联动请求，未覆盖它')
  if(currentUserId!==value.user_id)throw new Error('登录身份已经变化')
  store.setItem(key(value.user_id),JSON.stringify(value))
  if(JSON.stringify(bridgePending(currentUserId,store))!==JSON.stringify(value))throw new Error('待核对请求未能保存，本次不提交')
}
export function clearBridge(value:PendingBridge,currentUserId:number|undefined,store:Pick<Storage,'getItem'|'removeItem'>=localStorage){
  if(currentUserId!==value.user_id)throw new Error('登录身份已经变化')
  const prior=bridgePending(currentUserId,store)
  if(prior&&JSON.stringify(prior)!==JSON.stringify(value))throw new Error('另一待核对请求已经变化，未清除它')
  store.removeItem(key(value.user_id))
}
