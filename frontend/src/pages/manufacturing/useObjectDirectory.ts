import {useEffect,useState} from 'react'
import {manufacturingApi} from '../../api/manufacturing'
import type {NodeKind} from '../../api/manufacturing'
type Page=Awaited<ReturnType<typeof manufacturingApi.objectDirectory>>['data']

export function useObjectDirectory({q,kind='',offset,refresh=0,enabled=true,parentKind='',parentId=''}:{q:string;kind?:NodeKind|'';offset:number;refresh?:number;enabled?:boolean;parentKind?:NodeKind|'';parentId?:string}){
 const key=JSON.stringify([q,kind,offset,refresh,enabled,parentKind,parentId])
 const [result,setResult]=useState<{key:string;data?:Page;error?:string}|null>(null)
 useEffect(()=>{
  if(!enabled)return
  let active=true
  manufacturingApi.objectDirectory(q,kind,offset,parentKind,parentId).then(r=>{if(active)setResult({key,data:r.data})}).catch(()=>{if(active)setResult({key,error:'制造对象目录暂不可读取，请重新查询。'})})
  return()=>{active=false}
 },[q,kind,offset,refresh,enabled,parentKind,parentId,key])
 return result?.key===key?result:null
}
