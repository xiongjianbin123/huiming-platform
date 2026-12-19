export type SpareKind='mappings'|'plans'
export type SpareAction='approve'|'retire'|'link'|'verify'|'cancel'|'void'
export interface WmsPart { id:number;sku:string;name:string;unit:string;enable_serial?:number }
export interface WmsWarehouse { id:number;code:string|null;name:string;is_active:number }
export interface SpareSource { product:WmsPart;warehouse:WmsWarehouse }
export interface LedgerStock { quantity:string|null;updated_at:string|null;state:'ledger'|'unknown';reason:string }
export interface SpareHistory { id:number;actor:string;created_at:string;fields:{ action:SpareAction;reference:string;evidence:string };snapshot?:IssueSnapshot }
export interface IssueSnapshot { item:{ id:number;order_id:number;product_id:number;warehouse_id:number;quantity:number;serial_no:string|null;outbound_at:string };order:{ id:number;order_no:string;status:string;status_changed_at:string } }
export interface SpareRecord {
 id:number;status:string;revision:number;content_sha256:string;created_by:string;created_at:string;reference:string;evidence:string;source_current:boolean;source_problem:string;actions:SpareHistory[];checked_at:string;viewer_username?:string
 equipment_id?:string;equipment_name?:string;product_id?:number;warehouse_id?:number;warning_stock?:number;source?:SpareSource;stock?:LedgerStock;planned_quantity?:string|null;ledger_after_plans?:string|null;below_warning?:boolean|null
 mapping_id?:number;task_id?:number;quantity?:number;needed_on?:string;task?:{ id:number;equipment_id:string;title:string;owner:string };mapping?:SpareRecord|null;issued?:IssueSnapshot|null
}
export interface SparePage { items:SpareRecord[];total:number;offset:number;limit:number;has_more:boolean;partial:boolean;problems:{ id:number;reason:string }[];problems_total:number;checked_at:string;viewer_username:string }
export interface PartPage { products:WmsPart[];warehouses:WmsWarehouse[];total:number;offset:number;limit:number;has_more:boolean;problems_total:number;checked_at:string }
export interface IssueChoice { id:number;order_no:string;quantity:string;remaining:string;serial_no:string|null;outbound_at:string;source_sha256:string }
export interface IssuePage { items:IssueChoice[];total:number;offset:number;limit:number;has_more:boolean;problems_total:number;checked_at:string }
