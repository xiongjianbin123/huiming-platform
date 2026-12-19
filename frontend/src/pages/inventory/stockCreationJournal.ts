// Only the pending business form is persisted; authentication credentials are excluded.
export type PendingCreation={request_key:string;fields:Record<string,string|null>}
export type CreationStore=Pick<Storage,'getItem'|'setItem'|'removeItem'>
const uuid=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
export function journalKey(userId:number,kind:string){
  if(!Number.isSafeInteger(userId)||userId<=0||!['purchase','finished','dispatch'].includes(kind))throw new Error('当前账号或单据类型未能核对')
  return `hm-stock-creation:${userId}:${kind}`
}
export function readCreation(store:CreationStore,key:string):PendingCreation|null{
  const raw=store.getItem(key)
  if(raw===null)return null
  const value:unknown=JSON.parse(raw)
  if(!value||typeof value!=='object')throw new Error('待核对请求未能读取')
  const record=value as Partial<PendingCreation>
  if(typeof record.request_key!=='string'||!uuid.test(record.request_key)||!record.fields||typeof record.fields!=='object'||Array.isArray(record.fields)||Object.values(record.fields).some(v=>v!==null&&typeof v!=='string'))throw new Error('待核对请求未能读取')
  return record as PendingCreation
}
export function saveCreation(store:CreationStore,key:string,pending:PendingCreation){
  const previous=readCreation(store,key)
  if(previous&&JSON.stringify(previous)!==JSON.stringify(pending))throw new Error('已有待核对的创建请求，请重新打开表单核对，未覆盖它')
  store.setItem(key,JSON.stringify(pending))
  if(JSON.stringify(readCreation(store,key))!==JSON.stringify(pending))throw new Error('创建请求无法保存，本次未提交')
}
export function clearCreation(store:CreationStore,key:string,requestKey:string){
  const current=readCreation(store,key)
  if(current&&current.request_key!==requestKey)throw new Error('本地待核对请求已经变化，未清除它')
  store.removeItem(key)
}

export function newCreationKey(source:Pick<Crypto,'getRandomValues'>=crypto):string{
  const bytes=new Uint8Array(16)
  source.getRandomValues(bytes)
  bytes[6]=(bytes[6]&15)|64
  bytes[8]=(bytes[8]&63)|128
  const hex=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('')
  return `${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}`
}
