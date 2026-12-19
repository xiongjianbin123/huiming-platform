import type { UnitRoute, UnitRecord, TraceEvent, Issue } from '../../api/manufacturing'
export interface ReleaseSnapshot {unit:UnitRecord;route:UnitRoute|null;events:TraceEvent[];issues:Issue[];orders:unknown[];genealogy:{nodes:unknown[];edges:unknown[];materials:unknown[];history:unknown[]};laboratory:unknown[];first_articles:unknown[];reworks:unknown[]}
export interface ReleaseCheck {snapshot:ReleaseSnapshot;snapshot_sha256:string;software_ready:boolean;first_article_registered:boolean;captured_at:string;checks:{id:string;label:string;passed:boolean;state:string;detail:string}[]}
export interface ReleaseDeclaration {reference:string;evidence:string}
export interface ReleaseDeclarations {bom_material:ReleaseDeclaration;assembly_configuration:ReleaseDeclaration;labels_packaging:ReleaseDeclaration;final_test:ReleaseDeclaration;first_article_basis:ReleaseDeclaration;first_article_required:boolean}
export interface ReleaseItem {id:number;unit_id:string;status:string;effective_status:string;evidence_current:boolean;snapshot_sha256:string;revision:number;created_by:string;created_at:string;authorization_reference:string;authorized_on:string;evidence:string}
export interface ReleaseDetail extends ReleaseItem {snapshot:ReleaseSnapshot;declarations:ReleaseDeclarations;actions:{id:number;action:string;payload:{evidence:string;snapshot_sha256?:string};actor:string;created_at:string}[]}
