import client from '../../api/client'
import type { ManufacturingTask, ResponsibilityAssignment, TaskQueue } from './taskTypes'

export const responsibilityKinds=[['care','设备维护'],['issue','质量异常'],['hold','物料隔离'],['lab','实验室任务'],['rework','返工计划'],['first_article','首件关口']]
export const responsibilityStates:Record<string,string>={registered:'沿原登记',assigned:'已分派账号',unassigned:'已撤回分派',source_unknown:'原工作待核查',source_unreadable:'原依据待核查',source_changed:'原负责人变化',identity_changed:'对象身份变化',account_changed:'员工身份待核查',account_unavailable:'员工来源不可读',unreadable:'分派履历待核查',unavailable:'分派来源不可读'}
export interface ResponsibilityAccount {id:number;username:string;display_name:string;is_active:boolean;source_sha256:string}
export interface AccountDirectory {items:ResponsibilityAccount[];total:number;q:string;offset:number;has_more:boolean;checked_at:string}
export interface ResponsibilityTarget {
  kind:string;id:string;href:string;task:ManufacturingTask|null;assignment:ResponsibilityAssignment;source_sha256:string;
  can_assign:boolean;checked_at:string;viewer:TaskQueue['viewer'];history_offset:number;history_has_more:boolean;basis:string;
  history:{id:number;revision:number;actor:string;created_at:string;fields:{command:{action:string;reference:string;reason:string};registered_owner:string;assignee:ResponsibilityAccount|null}}[];
}
export interface ResponsibilityQueue {
  items:ManufacturingTask[];total:number;counts:Record<string,number>;offset:number;has_more:boolean;checked_at:string;
  viewer:TaskQueue['viewer'];partial:boolean;problems:TaskQueue['problems'];basis:string;
}
export interface ResponsibilityCommand {kind:string;object_id:number;revision:number;source_sha256:string;action:'assign'|'unassign';reference:string;reason:string;assignee_id?:number;assignee_sha256?:string}
export const responsibilityHref=(kind:string,id:string|number)=>`/manufacturing?section=responsibility&responsibility_kind=${encodeURIComponent(kind)}&responsibility_id=${encodeURIComponent(String(id))}`
export const responsibilityApi={
  listing:(kind:string,mode:string,q:string,offset:number)=>client.get<ResponsibilityQueue>('/api/manufacturing/responsibility',{params:{...(kind?{kind}:{}),mode,q,offset}}),
  target:(kind:string,id:string,history_offset=0)=>client.get<ResponsibilityTarget>('/api/manufacturing/responsibility/target',{params:{kind,object_id:id,history_offset}}),
  accounts:(q:string,offset=0)=>client.get<AccountDirectory>('/api/manufacturing/responsibility/accounts',{params:{q,offset}}),
  action:(payload:ResponsibilityCommand & {request_id:string})=>client.post<ResponsibilityTarget>('/api/manufacturing/responsibility/actions',payload),
}
