import client from './client'

export type EnvironmentOrigin = 'manual' | 'import' | 'simulation'
export type EnvironmentMetric = 'temperature' | 'humidity' | 'wrist_resistance' | 'surface_resistance' | 'floor_resistance' | 'ground_resistance'
export type EnvironmentAction = 'approve' | 'retire' | 'review' | 'void'
export interface EnvironmentFields {
 code:string;title:string;metric:EnvironmentMetric;zone_id:string;equipment_id:string;process_id:string;physical_serial:string
 lower:string|null;upper:string|null;criterion_reference:string;criterion_version:string;valid_from:string|null;valid_until:string|null
 calibration_reference:string;calibration_until:string|null;max_age_minutes:number;document_id:string;document_sha256:string;evidence:string
}
export interface EnvironmentCurrent {state:string;observation_id:number|null;value:string|null;observed_at:string|null;expires_at:string|null;raw_state?:string}
export interface EnvironmentReview {id:number;actor:string;created_at:string;fields:{action:EnvironmentAction;reference:string;evidence:string;content_sha256:string}}
export interface EnvironmentItem {
 id:number;fields:EnvironmentFields;status:'draft'|'active'|'retired';revision:number;content_sha256:string;metric_label:string;unit:string
 current:Record<EnvironmentOrigin,EnvironmentCurrent>;total_observations:number;partial:boolean;problems_total:number
}
export interface EnvironmentObservation {
 id:number;point_id:number;revision:number;content_sha256:string;status:'pending'|'reviewed'|'voided';created_by:string;created_at:string
 fields:{point_id:number;point_sha256:string;value:string;observed_at:string;origin:EnvironmentOrigin;quality:string;external_reference:string;reference:string;evidence:string}
 point:{id:number;fields:EnvironmentFields;content_sha256:string;created_by:string;created_at:string};actions:EnvironmentReview[]
 assessment:{state:string;within_registered_limits:boolean|null};original_assessment:{state:string;within_registered_limits:boolean}|null;source_current:boolean;unit:string
}
export interface EnvironmentDetail extends EnvironmentItem {
 created_by:string;created_at:string;viewer_username?:string;source:{state:string;current:boolean;document:{id:string;filename:string;sha256:string}|null}
 actions:EnvironmentReview[];observations:EnvironmentObservation[];history_outside_limits:number;history_pending:number
 filtered_observations:number;origin:EnvironmentOrigin;offset:number;limit:number;has_more:boolean;checked_at:string
 problems:{id:number;reason:string}[]
}
export interface EnvironmentList {
 items:EnvironmentItem[];total:number;offset:number;limit:number;has_more:boolean;partial:boolean;problems_total:number
 problems:{id:number;reason:string}[];viewer_username:string;checked_at:string;connection:string;metrics:{id:EnvironmentMetric;name:string;unit:string}[]
}
const base='/api/manufacturing/environment'
export const environmentApi={
 list:(params:{q:string;zone:string;metric:string;offset:number})=>client.get<EnvironmentList>(base+'/points',{params}),
 detail:(id:string,origin:EnvironmentOrigin,offset=0)=>client.get<EnvironmentDetail>(base+'/points/'+id,{params:{origin,offset}}),
 observation:(id:string)=>client.get<EnvironmentObservation>(base+'/observations/'+id),
 save:(path:string,body:object)=>client.post<EnvironmentDetail>(base+path,body),
}
