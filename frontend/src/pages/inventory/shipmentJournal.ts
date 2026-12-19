export type ShipmentPending={user_id:number;order_id:number;request_key:string;path:string;body:Record<string,unknown>}
const uuid=/^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i
const key=(id:number)=>`hm-shipment-pending:${id}`
const positive=(id:unknown):id is number=>typeof id==='number'&&Number.isSafeInteger(id)&&id>0
export function shipmentPending(user:number|undefined,store:Pick<Storage,'getItem'>=localStorage):ShipmentPending|null{
  if(!positive(user))throw new Error('当前登录身份待核对')
  const raw=store.getItem(key(user));if(raw===null)return null
  if(raw.length>500000)throw new Error('原装箱请求超过可核对范围，请保留原记录')
  const value=JSON.parse(raw) as ShipmentPending
  if(!value||value.user_id!==user||!positive(value.order_id)||!uuid.test(value.request_key)||!value.body||Array.isArray(value.body)||value.body.request_key!==value.request_key||typeof value.body.expected_fingerprint!=='string'||!/^[a-f0-9]{64}$/.test(value.body.expected_fingerprint)||!/^\/api\/shipments(?:\/batch|\/[1-9]\d*\/(?:actions|contents))?$/.test(value.path))throw new Error('原装箱请求未能核对，未自动重新提交')
  return value
}
export function saveShipment(value:ShipmentPending,user:number|undefined,store:Pick<Storage,'getItem'|'setItem'>=localStorage){
  if(value.user_id!==user)throw new Error('登录身份已变化')
  const prior=shipmentPending(user,store)
  if(prior&&JSON.stringify(prior)!==JSON.stringify(value))throw new Error('已有待核对的交付请求，未覆盖它')
  store.setItem(key(value.user_id),JSON.stringify(value))
  if(JSON.stringify(shipmentPending(user,store))!==JSON.stringify(value))throw new Error('原请求未能可靠保存，本次不提交')
}
export function clearShipment(value:ShipmentPending,user:number|undefined,store:Pick<Storage,'getItem'|'removeItem'>=localStorage){
  if(value.user_id!==user)throw new Error('登录身份已变化')
  const prior=shipmentPending(user,store)
  if(prior&&JSON.stringify(prior)!==JSON.stringify(value))throw new Error('另一原请求已变化，未清除它')
  store.removeItem(key(value.user_id))
  if(shipmentPending(user,store)!==null)throw new Error('原请求尚未清除，请先核对原回执')
}
