import client from '../../api/client'
export interface MonitoringFields {name:string;kind:'platform'|'recorder';url:string;login_url:string;embed_enabled:boolean;equipment_ids:string[];zone_ids:string[];reference:string;evidence:string}
export interface MonitoringScope {equipment:{id:string;name:string;zoneId:string;sopId:string|null}[];zones:{id:string;name:string}[];source_sha256:string}
export interface MonitoringRecord {id:number;fields:MonitoringFields|null;catalog_snapshot:{equipment:MonitoringScope['equipment'];zones:MonitoringScope['zones']}|null;status:string;source_current:boolean;ready:boolean;revision:number;content_sha256:string;created_by:string;created_at:string;checked_at:string;problem:string;remote_connection:'unverified';viewer:{username:string;is_admin:boolean};actions:{id:number;revision:number;action:string;reference:string;evidence:string;actor:string;created_at:string}[]}
export interface MonitoringList {items:MonitoringRecord[];total:number;offset:number;has_more:boolean;counts:Record<string,number>;partial:boolean;problems:{id:number;reason:string}[];problems_total:number;checked_at:string;viewer:MonitoringRecord['viewer'];basis:string}
export const monitoringStates:Record<string,string>={draft:'待核对',approved:'已核对入口',retired:'已停用'}
export const monitoringApi={
  scope:()=>client.get<MonitoringScope>('/api/manufacturing/monitoring/scope'),
  listing:(q:string,state:string,offset:number,equipment='')=>client.get<MonitoringList>('/api/manufacturing/monitoring',{params:{q,state,offset,equipment}}),
  detail:(id:string)=>client.get<MonitoringRecord>('/api/manufacturing/monitoring/'+encodeURIComponent(id)),
  create:(body:MonitoringFields&{source_sha256:string;request_id:string})=>client.post<MonitoringRecord>('/api/manufacturing/monitoring',body),
  action:(id:number,body:{revision:number;content_sha256:string;action:string;reference:string;evidence:string;request_id:string})=>client.post<MonitoringRecord>(`/api/manufacturing/monitoring/${id}/actions`,body),
}
export function monitoringWebsite(value:string,currentOrigin:string) {
  try {const u=new URL(value);return ['http:','https:'].includes(u.protocol)&&!u.username&&!u.password&&u.origin!==currentOrigin?u.href:''}catch{return ''}
}
