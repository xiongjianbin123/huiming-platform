import client from '../../api/client'
import type { ManufacturingTask, TaskQueue } from './taskTypes'

export interface AttentionItem {
  kind:string;id:string;task:(ManufacturingTask & {source_sha256:string})|null;href:string;
  status:'new'|'seen'|'snoozed'|'source_unknown'|'preference_unknown';source_sha256:string;source_changed:boolean;
  source_available:boolean;reason:string;
  personal:{revision:number|null;watched:boolean;associated:boolean;snooze_until:string|null;integrity:string;history_total:number};
}
export interface AttentionTarget extends AttentionItem {
  checked_at:string;viewer_username:string;history_offset:number;history_has_more:boolean;
  history:{id:number;revision:number;action:string;note:string;source_sha256:string;snooze_until:string|null;created_at:string}[];
}
export interface AttentionQueue {
  items:AttentionItem[];total:number;counts:Record<string,number>;offset:number;limit:number;has_more:boolean;
  checked_at:string;next_reminder_at:string|null;viewer:TaskQueue['viewer'];scopes:TaskQueue['scopes'];partial:boolean;source_problems:TaskQueue['problems'];basis:string;
}
export type AttentionAction='watch'|'unwatch'|'ack'|'snooze'
export const attentionApi={
  listing:(mode:string,q:string,kind:string,offset:number)=>client.get<AttentionQueue>('/api/manufacturing/attention',{params:{mode,q,...(kind?{kind}:{}),offset,limit:25}}),
  target:(kind:string,id:string,history_offset=0)=>client.get<AttentionTarget>('/api/manufacturing/attention/target',{params:{kind,object_id:id,history_offset}}),
  action:(payload:{request_id:string;kind:string;object_id:number;revision:number;source_sha256:string;action:AttentionAction;note:string;snooze_until?:string})=>client.post<AttentionTarget>('/api/manufacturing/attention/actions',payload),
}
