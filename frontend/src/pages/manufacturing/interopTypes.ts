export interface InteropProblem {field:string;reason:string}
export interface InteropDocument {id:string;filename:string;sha256:string;version:string;source_state?:string}
export interface InteropField {name:string;type:string;length:string;requirement:string;description:string;table_index:number;row_index:number;caption:string}
export interface InteropContract {id:string;document_id:string;table_code:string;title:string;captions:{table_index:number;text:string}[];problems:InteropProblem[];equipment_ids:string[];contract_sha256:string;field_count?:number;required_count?:number}
export interface InteropIndex {documents:InteropDocument[];contracts:InteropContract[];basis:string;external_connection:string}
export interface InteropDetail extends InteropContract {fields:InteropField[];document:InteropDocument;links:{id:string;name:string;href:string}[];association:string}
export interface InteropCheck {contract_id:string;contract_sha256:string;checked_at:string;missing:string[];errors:InteropProblem[];review:InteropProblem[];source_problems:InteropProblem[];checked_fields:string[];provided_fields:number;declared_fields:number;status:string;external_readiness:string;basis:string}
export interface InteropCandidate {order_id:number;order_no:string;source_fingerprint:string;fields:{field:string;source_field:string;value:string;basis:string}[];candidate_json:string;basis:string}
