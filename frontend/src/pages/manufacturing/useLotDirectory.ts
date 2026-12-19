import {useEffect,useState} from 'react'
import {manufacturingApi} from '../../api/manufacturing'
type Page=Awaited<ReturnType<typeof manufacturingApi.lotDirectory>>['data']
export function useLotDirectory(q:string,offset:number,refresh=0){
 const key=JSON.stringify([q,offset,refresh]);const [result,setResult]=useState<{key:string;data?:Page;error?:string}|null>(null)
 useEffect(()=>{let active=true;manufacturingApi.lotDirectory(q,offset).then(r=>{if(active)setResult({key,data:r.data})}).catch(()=>{if(active)setResult({key,error:'物料批次目录暂不可读取，请重新读取。'})});return()=>{active=false}},[q,offset,key])
 return result?.key===key?result:null
}
