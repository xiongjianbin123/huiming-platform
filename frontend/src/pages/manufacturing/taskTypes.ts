export interface ResponsibilityAssignment {
  state:string;record_id:number|null;revision:number|null;owner:string;original_owner:string;
  account:{id:number;username:string;display_name:string;is_active:boolean}|null;
  history_total:number|null;chain_sha256:string;problem:string;inherited_from?:{kind:string;id:string}|null;
}
export interface ManufacturingTask {
  kind:string;id:string;title:string;status:string;effective_status:string;href:string;original_href:string|null;
  owner:string;responsibility:'named'|'unassigned'|'role'|'unknown';original_owner?:string;assignment?:ResponsibilityAssignment;created_by:string;created_at:string;
  equipment_ids:string[];product_id:string;context:string[];next_step:string;review:boolean;
  permission:'administrator'|'other_administrator'|'workflow';deadline:string|null;deadline_label:string;
  past_due:boolean;due_today:boolean;evidence_changed:boolean;assigned_to_me:boolean;created_by_me:boolean;
  review_entry:{state:'not_review'|'administrator_required'|'other_reviewer'|'source_unreadable'|'eligible';reason:string};
}
export interface TaskQueue {
  q:string;kind:string;mode:string;offset:number;limit:number;total:number;has_more:boolean;
  items:ManufacturingTask[];summary:Record<string,number>;
  scopes:{kind:string;label:string;state:string;records:number|null;active:number|null}[];
  partial:boolean;problems_total:number;problems:{kind:string;id:string;href:string;reason:string}[];
  checked_at:string;as_of_day:string;viewer:{username:string;is_admin:boolean};basis:string;
}
