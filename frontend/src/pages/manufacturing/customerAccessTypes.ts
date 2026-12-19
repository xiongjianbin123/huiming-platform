import type { DeliveryPreview } from './deliveryTypes'
export type AccessKind = 'customer-identities' | 'customer-publications'
export type AccessAction = 'activate' | 'suspend' | 'publish' | 'revoke'
export interface AccessRecord {
 id:number;status:string;effective_status:string;revision:number;created_by:string;created_at:string;content_sha256:string;valid_until:string;authorization_reference:string;evidence:string;checked_at:string;viewer_username?:string
 shipment_tracking?:boolean;username?:string;display_name?:string;company?:string;password_change_required?:boolean;customer_id?:number;package_id?:number;public_id?:string;customer_name?:string;source_current?:boolean;publication_reviewers_excluded?:string[];source_problems?:string[];public_preview?:DeliveryPreview
 actions:{id:number;action:AccessAction;actor:string;created_at:string;payload:{authorization_reference:string;evidence:string}}[]
}
export interface AccessList {items:AccessRecord[];total:number;offset:number;limit:number;has_more:boolean;partial:boolean;problems:{id:number;reason:string}[];viewer_username:string;checked_at:string}
