export interface QualityRecord {
  id:string; kind:string; href:string; serial:string; product_id:string; equipment_id:string; process_id:string;
  scope:string; title:string; result:'pass'|'fail'; occurred_at:string; recorded_at:string; day:string;
  measured:number|null; lower:number|null; upper:number|null; unit:string|null;
  calibration:{ certificate:string; review_after_inspection?:boolean }|null;
  lab:{task_id:number; sample_id:string; test_id:string}|null;
  condition_id:string; attempt:number; first_href:string; issue:{id:number;status:string}|null;
}
export interface QualityCounts { attempts:number; pass:number; fail:number; retests:number }
export interface QualityAnalysis {
  checked_at:string; filters:QualityFilters; partial:boolean; linked_duplicates:number;
  problems_total:number; problems:{kind:string;id:string;href:string;reason:string}[];
  sources:{kind:string;state:string;rows:number|null}[];
  summary:QualityCounts & {first:number;first_pass:number;first_pass_percent:number|null;objects:number;unresolved:number;recovered_failures:number};
  daily:(QualityCounts & {day:string})[]; equipment:(QualityCounts & {id:string})[];
  signals:{code:string;title:string;rule:string;count:number;evidence:QualityRecord[]}[];
  offset:number;limit:number;total:number;has_more:boolean;items:QualityRecord[];basis:string;
}
export interface QualityFilters {scope:string;product:string;equipment:string;process:string;start:string;end:string}
