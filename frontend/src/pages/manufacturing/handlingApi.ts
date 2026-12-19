import client from '../../api/client'
import type { MaterialLot, Catalog } from '../../api/manufacturing'

export const handlingOperations = {storage:'储存',thaw:'回温',mix:'搅拌',open:'开封',dry:'干燥处理',reseal:'重新封装',use:'使用登记',discard:'报废登记'}
export interface HandlingRecord {
  id:number;created_by:string;created_at:string;status:'pending'|'reviewed'|'voided';revision:number;content_sha256:string;basis_current:boolean;duration_minutes:string|null
  fields:{operation:keyof typeof handlingOperations;started_at:string;ended_at:string|null;origin:'manual'|'import'|'simulation';external_reference:string;equipment_id:string;process_id:string;location:string;temperature_c:string|null;humidity_rh:string|null;reference:string;criterion_reference:string;evidence:string}
  catalog:{equipment:Catalog['equipment'][number]|null;process:Catalog['processes'][number]|null}
  actions:{id:number;actor:string;created_at:string;fields:{action:'review'|'void';reference:string;evidence:string}}[]
}
export interface HandlingSummary {id:number;operation:keyof typeof handlingOperations;occurred_at:string;status:string;basis_current:boolean;same_time_records:boolean}
export interface HandlingPackage {
 id:number;code:string;lot_id:number;created_by:string;created_at:string;revision:number;content_sha256:string;basis_current:boolean
 fields:{kind:'msd'|'solder_paste';label:string;msl_label:string;quantity:string|null;reference:string;evidence:string}
 lot:{fields:MaterialLot;sha256:string};last_record:HandlingSummary|null;records:HandlingRecord[];records_total:number;actual_records:number;simulation_records:number;record_scope:'actual'|'simulation';record_offset:number;has_more:boolean;assessment:string
}
export const handlingApi={
 directory:(q='',offset=0,lot_id?:number)=>client.get<{items:{id:number;code:string;lot_id:number;readable:boolean;kind?:string;label?:string;last_record?:HandlingSummary|null;basis_current?:boolean}[];total:number;offset:number;has_more:boolean}>('/api/manufacturing/handling/packages',{params:{q,offset,lot_id}}),
 lot:(id:number)=>client.get<{fields:MaterialLot;sha256:string}>(`/api/manufacturing/handling/lot/${id}`),
 detail:(id:number,scope='actual',offset=0)=>client.get<HandlingPackage>(`/api/manufacturing/handling/packages/${id}`,{params:{scope,offset}}),
 create:(data:unknown)=>client.post<HandlingPackage>('/api/manufacturing/handling/packages',data),
 record:(id:number,data:unknown)=>client.post<HandlingPackage>(`/api/manufacturing/handling/packages/${id}/records`,data),
 act:(id:number,data:unknown)=>client.post<HandlingPackage>(`/api/manufacturing/handling/records/${id}/actions`,data),
}
