export interface ReplayEntry {
  key:string;kind:string;title:string;href:string;recorded_at:string|null;occurred_at:string|null;precision:'instant'|'day'|'registration'|'unknown';actor:string;evidence:string;relation:string;result:string|null;equipment_id:string;process_id:string
  facts:{label:string;value:string}[];links:{label:string;href:string}[];problems:string[];sequence:number;browse_evidence:Record<string,number>|null;previous_key:string|null;next_key:string|null
}
export interface ReplayResult {
  unit:{id:string;product_id:string;lot:string;order_ref:string;status:string};mode:'recorded'|'actual';kind:string;offset:number;limit:number;total:number;all_records:number;has_more:boolean;items:ReplayEntry[];selected_key:string|null
  scopes:{kind:string;label:string;records:number;state:string}[];counts:Record<string,number>;partial:boolean;problems:{kind:string;key:string|null;reason:string}[];checked_at:string;basis:string
}
