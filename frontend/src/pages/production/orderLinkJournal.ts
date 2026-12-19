export type PendingOrderLink={kind:'create'|'action';path:string;body:Record<string,unknown>;request_key:string;user_id:number;order_id:number}
const uuid=/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i
const key=(id:number)=>`hm-order-link:${id}`
export function orderLinkPending(id:number|undefined,store:Pick<Storage,'getItem'>=localStorage):PendingOrderLink|null{
  if(!Number.isSafeInteger(id)||!id||id<1)throw new Error('当前登录身份待核对')
  const raw=store.getItem(key(id))
  if(raw===null)return null
  const value=JSON.parse(raw) as PendingOrderLink
  if(!value||!Number.isSafeInteger(value.order_id)||value.order_id<1||value.user_id!==id||!uuid.test(value.request_key)||!value.body||value.body.request_key!==value.request_key||typeof value.body.expected_fingerprint!=='string'||!/^[a-f0-9]{64}$/.test(value.body.expected_fingerprint))throw new Error('待核对订单关联请求未能读取')
  if(!((value.kind==='create'&&/^\/api\/order-links\/orders\/[1-9]\d*$/.test(value.path))||(value.kind==='action'&&/^\/api\/order-links\/[1-9]\d*\/actions$/.test(value.path))))throw new Error('原请求类型或路径待核对')
  return value
}
export function saveOrderLink(value:PendingOrderLink,currentUserId:number|undefined,store:Pick<Storage,'getItem'|'setItem'>=localStorage){
  const prior=orderLinkPending(currentUserId,store)
  if(prior&&JSON.stringify(prior)!==JSON.stringify(value))throw new Error('已有待核对的订单关联请求，未覆盖它')
  if(currentUserId!==value.user_id)throw new Error('登录身份已经变化')
  store.setItem(key(value.user_id),JSON.stringify(value))
  if(JSON.stringify(orderLinkPending(currentUserId,store))!==JSON.stringify(value))throw new Error('待核对请求未能保存，本次不提交')
}
export function clearOrderLink(value:PendingOrderLink,currentUserId:number|undefined,store:Pick<Storage,'getItem'|'removeItem'>=localStorage){
  if(currentUserId!==value.user_id)throw new Error('登录身份已经变化')
  const prior=orderLinkPending(currentUserId,store)
  if(prior&&JSON.stringify(prior)!==JSON.stringify(value))throw new Error('另一待核对请求已经变化，未清除它')
  store.removeItem(key(value.user_id))
}
