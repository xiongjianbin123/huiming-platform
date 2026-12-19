import type {DeliveryList,DeliveryDetail,DeliveryCandidates} from '../pages/manufacturing/deliveryTypes'
import type {SignalMatrix,SignalHistory,SignalRecord} from '../pages/manufacturing/signalTypes'
import type {ToolDetail,ToolList} from '../pages/manufacturing/toolingTypes'
import type {InteropIndex,InteropDetail,InteropCheck,InteropCandidate} from '../pages/manufacturing/interopTypes'
import type { ReplayResult } from '../pages/manufacturing/timelineTypes'
import type { TaskQueue } from '../pages/manufacturing/taskTypes'
import type { EnergyList,EnergyDetail,EnergyReference } from '../pages/manufacturing/energyTypes'
import type { QualityAnalysis, QualityFilters } from '../pages/manufacturing/qualityTypes'
import type { SearchResult } from '../pages/manufacturing/searchTypes'
import type { ReleaseCheck,ReleaseDetail,ReleaseItem } from '../pages/manufacturing/releaseTypes'
import client from './client'
import type { LabDetail, LabList } from '../pages/manufacturing/laboratoryTypes'
import type { FirstArticleGate, FirstArticleDetail } from '../pages/manufacturing/firstArticleTypes'
import type { ReworkCase, ReworkDetail } from '../pages/manufacturing/reworkTypes'
export interface FactoryEquipment { id: string; name: string; brand: string; model: string; category: string; zoneId: string; sopId: string | null; description: string; position: number[]; factoryPlacement?: string; positionEvidence?: { source: string; note: string } }
export interface FactoryProduct { id: string; name: string; family: string; description: string; image: string; route_status: string; official_name?: string; model?: string; gallery?: string[]; intro?: string; tags?: string[]; features?: string[]; diagrams?: string[]; source_anchor?: string; image_kind?: string; tables?: {title: string; rows: {text: string; colSpan: number; rowSpan: number}[][]}[] }
export interface FactoryProcess { id: string; name: string; order: number; station: string; note: string }
export interface Catalog { equipment: FactoryEquipment[]; products: FactoryProduct[]; processes: FactoryProcess[]; zones: { id: string; name: string; category: string }[] }
export interface UnitRecord { id: string; product_id: string; lot: string; order_ref: string; status: string; created_at: string; created_by: string; revision: number; material_holds?: MaterialHoldReference[] }
export interface CalibrationReference { approval_id: number; submission_id: number; task_id: number; equipment_id: string; certificate: string; valid_from: string; valid_until: string; reviewer: string; reviewed_at: string; submission_evidence: string; review_evidence: string; inspected_on?: string; date_timezone?: string; review_after_inspection?: boolean }
export interface TraceEvent { id: number; created_at: string; actor: string; payload: { rework_reference?: { case_id:number; step_id:string; plan_sha256:string; review_after_event:boolean }; lab_reference?: { task_id: number; sample_id: string; test_id: string; result_id: number }; route_reference?: { version_id: number; version_label: string; step_id: string | null; first_article_references?: {gate_id:number;report_sha256:string;review_after_event:boolean}[]; mode?: string; review_after_event?: boolean }; kind: string; title: string; equipment_id: string; process_id: string; evidence: string; result: string | null; inspection_scope?: string | null; calibration_reference?: CalibrationReference | null; calibration_reference_status?: string; measured: number | null; lower: number | null; upper: number | null; unit: string; source: string; occurred_at: string | null } }
export interface Issue { id: number; unit_id: string; event_id: number; title: string; status: string; owner: string; evidence: string; revision: number }
export interface UnitDetail extends UnitRecord { release?: {id:number;status:string;effective_status:string;evidence_current:boolean;snapshot_sha256:string}|null; first_article_gates?: {id:number;title:string;status:string;lab_task_id:number;revision:number}[]; rework_cases?: { id:number; owner:string; status:string; plan_sha256:string }[]; laboratory_tasks?: { id: number; title: string; scope: string; status: string; sample_id: string }[]; route?: UnitRoute | null; events: TraceEvent[]; issues: Issue[]; order_links: { id: number; erp_order_id: number; mapping_id: number; snapshot: OrderSnapshot; evidence: string; actor: string; created_at: string }[]; material_links: { id: number; lot_id: number; supplier: string; supplier_lot: string; quantity: string; unit: string; occurred_on: string; evidence: string; actor: string; created_at: string; source_snapshot: MaterialSource }[] }
export interface OrderSnapshot { id: number; order_no: string; product_code: string; product_name: string; model: string; quantity: string | null; status: string; planned_start: string | null; planned_finish: string | null; source: string; fingerprint?: string }
export interface ProductMapping { id: number; erp_code: string; product_id: string; previous_id: number; evidence: string; actor: string; created_at: string; source_snapshot: OrderSnapshot }
export interface OrderRecord extends OrderSnapshot { mapping: ProductMapping | null; registered_units?: number }
export interface BomItem { id: number; code: string; name: string; model: string; unit: string; required: string | null; available: string | null; group_required: string | null; shortfall: string | null; check: string; start_date: string | null; end_date: string | null; warnings: string[] }
export interface OrderDetail extends OrderRecord { fingerprint: string; units: UnitRecord[]; observed_at: string; bom: { as_of: string; items: BomItem[]; warnings: string[]; basis: string } }
export interface MaterialSource { source: string; id: number; code: string; name: string; model: string; unit: string; location: string; quantity: string | null; fingerprint?: string; warehouse_code?: string; warehouse_name?: string; bin?: string }
export interface MaterialLot { id: number; source: string; source_id: number; source_snapshot: MaterialSource; supplier: string; supplier_lot: string; unit: string; expires_on: string | null; received_quantity: string | null; evidence: string; actor: string; created_at: string; active_hold_id?: number | null }
export interface MaterialLotDetail extends MaterialLot { holds?: MaterialHold[]; linked_quantity: string; board_links: { id: number; board_id: string; name: string; part_no: string; quantity: string; occurred_on: string; evidence: string }[]; links: { id: number; unit_id: string; quantity: string; occurred_on: string; product_id: string; status: string; evidence: string }[] }
export type NodeKind = 'board' | 'unit' | 'package'
export interface GenealogyNode { id: string; kind: NodeKind; name: string; part_no: string; version_label: string; lot: string; evidence: string; revision: number; status: string; created_at: string; material_holds?: MaterialHoldReference[] }
export interface MaterialHoldReference { id: number; lot_id: number; title: string; status: string; owner: string; supplier_lot: string; association: 'current' | 'historical' }
export interface MaterialHold { id: number; lot_id: number; title: string; status: 'open' | 'investigating' | 'submitted' | 'closed'; owner: string; detected_at: string; evidence: string; revision: number; actor: string; created_at: string; supplier: string; supplier_lot: string }
export interface MaterialHoldDetail extends MaterialHold { source_snapshot: MaterialSource; basis: string; operational_scope: string; impact_captured_at: string | null; objects: (GenealogyNode & { association: 'current' | 'historical'; first_possible_exposure_at: string })[]; events: { id: number; action: string; evidence: string; report_number: string; owner: string; actor: string; created_at: string }[] }
export interface AssemblyEdge { id: number; parent_kind: NodeKind; parent_id: string; child_kind: NodeKind; child_id: string; occurred_at: string; evidence: string; actor: string; created_at: string; removal_id: number | null; removed_at: string | null; removal_evidence: string | null; removed_by: string | null }
export interface GenealogyGraph { root: GenealogyNode; nodes: GenealogyNode[]; edges: AssemblyEdge[]; materials: { id: number; lot_id: number; quantity: string; occurred_on: string; evidence: string; supplier: string; supplier_lot: string; unit: string; node_kind: NodeKind; node_id: string; source_snapshot: MaterialSource }[]; history: AssemblyEdge[]; as_of: string; observed_at: string; quality_basis: string; material_basis: string }
export interface Overview { units: number; events: number; held: number; open_issues: number; material_hold_cases?: number; material_affected_units?: number; connected_equipment: number; live_status: string; recent_events: (TraceEvent & { unit_id: string })[] }
export interface AuditRecord { id: number; object_type: string; object_id: string; action: string; actor: string; created_at: string }
export interface CareTask { id: number; equipment_id: string; kind: string; title: string; owner: string; due_date: string; evidence: string; status: string; revision: number; created_at: string; created_by: string; equipment_name?: string; past_due?: boolean }
export interface CareDetail extends CareTask { latest_submission_actor: string | null; review_rule: string; events: { id: number; action: string; evidence: string; actor: string; created_at: string; payload: { certificate: string; valid_from: string | null; valid_until: string | null } }[] }
export interface CareList { tasks: CareTask[]; as_of: string; timezone: string; total: number; offset: number; limit: number; has_more: boolean; checked_at: string; basis: string; summary: { records: number | null; open: number | null; overdue: number | null; pending_review: number | null }; partial: boolean; problems_total: number; problems: { task_id: number; reason: string }[]; calibration_problems_total: number; calibration_problems: { task_id: number; reason: string }[]; calibration: Record<string, { task_id: number; approval_id: number; certificate: string; valid_from: string; valid_until: string; reviewer: string; submitted_by: string; reviewed_at: string; independent_review: boolean; status: string }> }
const base = '/api/manufacturing'
export interface EngineeringDocument { id: string; title: string; filename: string; sha256: string; bytes: number; kind: string; state: string; source_state: string; process_ids: string[]; equipment_ids: string[]; declared_id: string; version: string; issued_on: string; anchors: string[]; notes: string[] }
export interface TourMapping { id: string; order: number; name: string; equipment_id: string; process_ids: string[]; catalog_sop_id: string | null; legacy_process_id: string | null; state: string; note: string }
export interface EngineeringEvidence { version: number; basis: string; documents: EngineeringDocument[]; tour_nodes: TourMapping[]; processes_without_tour: string[]; factory_source_state: string; approval_status: string }
export interface RouteStep { id: string; name: string; kind: 'process' | 'inspection'; process_id: string; equipment_ids: string[]; basis: string; document_ids: string[]; inspection_scope: 'individual' | 'sampling' | 'type' | 'research' | null; calibration_required: boolean; measurement: { lower: number; upper: number; unit: string; basis: string } | null }
export interface RouteContent { bom_version: string; pcb_version: string; firmware_version: string; configuration: string; steps: RouteStep[]; document_snapshots?: Record<string, { id: string; filename: string; sha256: string; version: string }> }
export interface RouteVersion { id: number; product_id: string; version_label: string; previous_id: number | null; status: 'draft' | 'pending_review' | 'reviewed' | 'retired'; revision: number; created_by: string; created_at: string }
export interface RouteVersionDetail extends RouteVersion { review_participants: string[]; review_eligibility?: { can_approve: boolean; reason: string; current_account: string; independent_approval: boolean }; content: RouteContent; content_sha256: string; history: { id: number; content: RouteContent; content_sha256: string; evidence: string; actor: string; created_at: string }[]; actions: { id: number; action: string; actor: string; created_at: string; payload: { evidence: string; approval_reference: string; approved_on: string | null } }[] }
export interface UnitRoute { id: number; version_id: number; version_status: string; snapshot: { product_id: string; version_label: string; content: RouteContent; content_sha256: string; approval: RouteVersionDetail['actions'][number] }; evidence: string; actor: string; created_at: string; progress: { step_id: string; completed: boolean; unresolved_failure: boolean; events: { event_id: number; result: string | null; kind: string }[] }[]; next_step: RouteStep | null; completed: boolean }
export interface RecoveryBackup { id: string; status: 'verified' | 'verified_with_warnings' | 'invalid'; error?: string; created_at?: string; checked_at?: string; warnings?: number; bytes?: number; consistency?: string; code_revision?: string | null; dirty_code?: boolean; drill_errors?: number; databases?: { name: string; tables: number; rows: number; foreign_key_violations: number; foreign_key_findings?: { table: string; record_id: number | null; referenced_table: string; columns: string[] }[]; integrity: string }[]; drills?: { verified_at: string; status: string; warnings: number }[] }
export interface BackupScheduleStatus {observed_at?:string;enabled:boolean;running:boolean;phase:string;reason:string;next_due_at?:string|null;last_attempt_at?:string|null;last_success_at?:string|null;last_bundle_id?:string|null;error?:string|null;interval_seconds?:number;retry_seconds?:number;retention:string}
export interface RecoveryStatus { schedule:BackupScheduleStatus; checked_at: string; backups: RecoveryBackup[]; total:number; page:number; page_size:number; latest_backup:RecoveryBackup|null; scope: string; retention: string; scheduled: boolean; freshness_hours: number; production_restore_supported: boolean }
export const manufacturingApi = {
  delivery:(q='',state='',offset=0)=>client.get<DeliveryList>(`${base}/delivery`,{params:{q,state,offset,limit:25}}),
  deliveryDetail:(id:number)=>client.get<DeliveryDetail>(`${base}/delivery/${id}`),
  deliveryCandidates:(q='',offset=0)=>client.get<DeliveryCandidates>(`${base}/delivery-candidates`,{params:{q,offset,limit:25}}),
  createDelivery:(data:unknown)=>client.post<{id:number}>(`${base}/delivery`,data),
  actDelivery:(id:number,data:unknown)=>client.post<{id:number}>(`${base}/delivery/${id}/actions`,data),
  interopIndex:()=>client.get<InteropIndex>(`${base}/interop`),
  interopContract:(id:string)=>client.get<InteropDetail>(`${base}/interop/contracts/${encodeURIComponent(id)}`),
  interopCheck:(id:string,hash:string,payload_text:string)=>client.post<InteropCheck>(`${base}/interop/contracts/${encodeURIComponent(id)}/check`,{contract_sha256:hash,payload_text}),
  interopOrder:(id:number)=>client.get<InteropCandidate>(`${base}/interop/production-orders/${id}`),
  interopFile:(id:string)=>client.get(`${base}/interop/documents/${encodeURIComponent(id)}/file`,{responseType:'blob'}),
  timeline: (serial:string,mode:string,kind:string,offset:number,focus:string) => client.get<ReplayResult>(`${base}/units/${encodeURIComponent(serial)}/timeline`,{params:{mode,kind,offset,focus}}),
  energyMeters: (q='',offset=0) => client.get<EnergyList>(`${base}/energy/meters`,{params:{q,offset,limit:25}}),
  energyMeter: (id:number,start='',end='',offset=0) => client.get<EnergyDetail>(`${base}/energy/meters/${id}`,{params:{start:start||undefined,end:end||undefined,offset,limit:25}}),
  createEnergyMeter: (data:unknown) => client.post<EnergyDetail>(`${base}/energy/meters`,data),
  actEnergyMeter: (id:number,data:unknown) => client.post<EnergyDetail>(`${base}/energy/meters/${id}/actions`,data),
  recordEnergy: (id:number,data:unknown) => client.post<EnergyDetail>(`${base}/energy/meters/${id}/readings`,data),
  voidEnergy: (id:number,data:unknown) => client.post<EnergyDetail>(`${base}/energy/readings/${id}/void`,data),
  energyReference: () => client.get<EnergyReference>(`${base}/energy/design-reference`),
  energyReferenceFile: () => client.get<Blob>(`${base}/energy/design-reference/file`,{responseType:'blob'}),
  tasks: (q:string,kind:string,mode:string,offset=0) => client.get<TaskQueue>(`${base}/tasks`,{params:{q,kind,mode,offset,limit:25}}),
  issue: (id:number) => client.get<Issue>(`${base}/issues/${id}`),
  quality: (filters:QualityFilters,offset=0) => client.get<QualityAnalysis>(`${base}/quality/analysis`,{params:{...filters,start:filters.start||undefined,end:filters.end||undefined,offset,limit:25}}),
  search: (q:string,kind:string,offset=0) => client.get<SearchResult>(`${base}/search`,{params:{q,kind,offset,limit:25}}),
  releases: () => client.get<{items:ReleaseItem[];limit:number}>(`${base}/releases`),
  releaseDirectory: (q='',offset=0) => client.get<{items:ReleaseItem[];total:number;offset:number;limit:number;has_more:boolean}>(`${base}/releases/directory`,{params:{q,offset}}),
  releaseCheck: (serial:string) => client.get<ReleaseCheck>(`${base}/releases/check/${encodeURIComponent(serial)}`),
  release: (id:number) => client.get<ReleaseDetail>(`${base}/releases/${id}`),
  submitRelease: (data:unknown) => client.post<ReleaseDetail>(`${base}/releases`,data),
  actRelease: (id:number,data:unknown) => client.post<ReleaseDetail>(`${base}/releases/${id}/actions`,data),
  firstArticles: () => client.get<{items:FirstArticleGate[];limit:number}>(base + '/first-articles'),
  firstArticle: (id:number) => client.get<FirstArticleDetail>(base + '/first-articles/' + id),
  createFirstArticle: (data:unknown) => client.post<FirstArticleDetail>(base + '/first-articles',data),
  actFirstArticle: (id:number,data:unknown) => client.post<FirstArticleDetail>(base + '/first-articles/' + id + '/actions',data),
  reworks: () => client.get<{items:ReworkCase[];limit:number;as_of:string}>(base + '/reworks'),
  rework: (id:number) => client.get<ReworkDetail>(base + '/reworks/' + id),
  createRework: (data:unknown) => client.post<ReworkDetail>(base + '/reworks',data),
  actRework: (id:number,data:unknown) => client.post<ReworkDetail>(base + '/reworks/' + id + '/actions',data),
  recordRework: (id:number,data:unknown) => client.post<ReworkDetail>(base + '/reworks/' + id + '/records',data),
  laboratory: (q = '') => client.get<LabList>(base + '/laboratory', { params: { q } }),
  labTask: (id: number) => client.get<LabDetail>(base + '/laboratory/' + id),
  createLabTask: (data: unknown) => client.post<LabDetail>(base + '/laboratory', data),
  recordLabResult: (id: number, data: unknown) => client.post<LabDetail>(base + '/laboratory/' + id + '/results', data),
  actLabTask: (id: number, data: unknown) => client.post<LabDetail>(base + '/laboratory/' + id + '/actions', data),
  recovery: (page=1) => client.get<RecoveryStatus>(base + '/recovery', {params:{page,page_size:10}}),
  recoverySchedule: () => client.get<BackupScheduleStatus>(base + '/recovery/schedule'),
  routeVersions: (product_id = '') => client.get<RouteVersion[]>(base + '/route-versions', { params: { product_id } }),
  routeVersion: (id: number) => client.get<RouteVersionDetail>(base + '/route-versions/' + id),
  createRouteVersion: (data: unknown) => client.post<RouteVersionDetail>(base + '/route-versions', data),
  reviseRouteVersion: (id: number, data: unknown) => client.post<RouteVersionDetail>(base + '/route-versions/' + id + '/revisions', data),
  actRouteVersion: (id: number, data: unknown) => client.post<RouteVersionDetail>(base + '/route-versions/' + id + '/actions', data),
  bindRoute: (serial: string, data: unknown) => client.post<UnitDetail>(base + '/units/' + encodeURIComponent(serial) + '/route', data),
  engineering: (equipment_id = '', process_id = '') => client.get<EngineeringEvidence>(`${base}/engineering`, { params: { equipment_id, process_id } }),
  engineeringFile: (id: string) => client.get<Blob>(`${base}/engineering/documents/${encodeURIComponent(id)}/file`, { responseType: 'blob' }),
  materialHolds: (q = '') => client.get<MaterialHold[]>(`${base}/material-holds`, { params: { q } }),
  materialHold: (id: number) => client.get<MaterialHoldDetail>(`${base}/material-holds/${id}`),
  createMaterialHold: (data: unknown) => client.post<MaterialHoldDetail>(`${base}/material-holds`, data),
  actMaterialHold: (id: number, data: unknown) => client.post<MaterialHoldDetail>(`${base}/material-holds/${id}/actions`, data),
  objectDirectory: (q='',kind:NodeKind|''='',offset=0,parentKind:NodeKind|''='',parentId='') => client.get<{items:(GenealogyNode & {order_ref:string})[];total:number;offset:number;limit:number;has_more:boolean}>(`${base}/genealogy/directory`,{params:{q,kind:kind||undefined,offset,parent_kind:parentKind||undefined,parent_id:parentId}}),
  traceObjects: (q = '', kind?: NodeKind) => client.get<{ items: GenealogyNode[]; limit: number }>(`${base}/genealogy/objects`, { params: { q, kind } }),
  createTraceObject: (data: unknown) => client.post<GenealogyNode>(`${base}/genealogy/objects`, data),
  genealogy: (kind: NodeKind, id: string, as_of?: string) => client.get<GenealogyGraph>(`${base}/genealogy/${kind}/${encodeURIComponent(id)}`, { params: { as_of } }),
  attachComponent: (data: unknown) => client.post<GenealogyGraph>(`${base}/genealogy/attachments`, data),
  removeComponent: (id: number, data: unknown) => client.post<GenealogyGraph>(`${base}/genealogy/attachments/${id}/remove`, data),
  boardMaterial: (id: string, data: unknown) => client.post<GenealogyGraph>(`${base}/genealogy/boards/${encodeURIComponent(id)}/materials`, data),
  catalog: (signal?: AbortSignal) => client.get<Catalog>(`${base}/catalog`, signal ? { signal, timeout: 10000, quietConnectionErrors: true } : undefined),
  overview: (signal?: AbortSignal) => client.get<Overview>(`${base}/overview`, signal ? { signal, timeout: 10000, quietConnectionErrors: true } : undefined),
  units: (q = '') => client.get<UnitRecord[]>(`${base}/units`, { params: { q } }),
  unit: (serial: string) => client.get<UnitDetail>(`${base}/units/${encodeURIComponent(serial)}`),
  createUnit: (data: { serial: string; product_id: string; lot: string; order_ref: string }) => client.post<UnitDetail>(`${base}/units`, data),
  appendEvent: (serial: string, data: unknown) => client.post<UnitDetail>(`${base}/units/${encodeURIComponent(serial)}/events`, data),
  issues: (signal?: AbortSignal) => client.get<Issue[]>(`${base}/issues`, signal ? { signal, timeout: 10000, quietConnectionErrors: true } : undefined),
  actIssue: (id: number, data: { revision: number; action: string; owner: string; evidence: string }) => client.post<Issue>(`${base}/issues/${id}/actions`, data),
  audit: (signal?: AbortSignal) => client.get<AuditRecord[]>(`${base}/audit`, signal ? { signal, timeout: 10000, quietConnectionErrors: true } : undefined),
  calibrations: (equipment_id: string) => client.get<CalibrationReference[]>(`${base}/calibrations`, { params: { equipment_id } }),
  signals: (origin='import',q='',zone='',process='',state='') => client.get<SignalMatrix>(`${base}/signals`,{params:{origin,q,zone,process,state}}),
  signalHistory: (equipment:string,origin='import',offset=0) => client.get<SignalHistory>(`${base}/signals/equipment/${encodeURIComponent(equipment)}`,{params:{origin,offset,limit:25}}),
  signalRecord: (id:number) => client.get<SignalRecord>(`${base}/signals/records/${id}`),
  createSignal: (data:unknown) => client.post<SignalRecord>(`${base}/signals`,data),
  actSignal: (id:number,data:unknown) => client.post<SignalRecord>(`${base}/signals/records/${id}/actions`,data),
  tooling: (q='',equipment='',state='',offset=0) => client.get<ToolList>(`${base}/tooling`,{params:{q,equipment,state,offset,limit:25}}),
  toolingDetail: (id:number,offset=0) => client.get<ToolDetail>(`${base}/tooling/${id}`,{params:{offset,limit:25}}),
  createTooling: (data:unknown) => client.post<ToolDetail>(`${base}/tooling`,data),
  actTooling: (id:number,data:unknown) => client.post<ToolDetail>(`${base}/tooling/${id}/actions`,data),
  useTooling: (id:number,data:unknown) => client.post<ToolDetail>(`${base}/tooling/${id}/usages`,data),
  voidToolingUsage: (id:number,usage:number,data:unknown) => client.post<ToolDetail>(`${base}/tooling/${id}/usages/${usage}/void`,data),
  care: (q='',kind='',status='',equipment='',overdue=false,offset=0) => client.get<CareList>(`${base}/care`,{params:{q,kind,status,equipment,overdue,offset,limit:25}}),
  careDetail: (id: number) => client.get<CareDetail>(`${base}/care/${id}`),
  createCare: (data: unknown) => client.post<CareDetail>(`${base}/care`, data),
  actCare: (id: number, data: unknown) => client.post<CareDetail>(`${base}/care/${id}/actions`, data),
  orders: (q = '', offset = 0, limit = 25) => client.get<{ items: OrderRecord[]; total: number; limit: number; offset: number; has_more: boolean; observed_at: string }>(`${base}/orders`, { params: { q, offset, limit } }),
  order: (id: number, as_of?: string) => client.get<OrderDetail>(`${base}/orders/${id}`, { params: as_of ? { as_of } : {} }),
  confirmMapping: (data: unknown) => client.post<ProductMapping>(`${base}/mappings`, data),
  linkOrder: (serial: string, data: unknown) => client.post<UnitDetail>(`${base}/units/${encodeURIComponent(serial)}/order`, data),
  materialSources: (q = '') => client.get<MaterialSource[]>(`${base}/materials/source`, { params: { q } }),
  materialSourceDirectory: (source: 'erp' | 'wms', q = '', offset = 0) => client.get<{source: 'erp' | 'wms'; items: MaterialSource[]; total: number; offset: number; limit: number; has_more: boolean; observed_at: string}>(`${base}/materials/source-directory`, { params: { source, q, offset, limit: 25 } }),
  materialSource: (source: string, id: number) => client.get<MaterialSource>(`${base}/materials/source/${source}/${id}`),
  lotDirectory: (q = '', offset = 0) => client.get<{items: (MaterialLot & {source_readable: boolean})[]; total: number; offset: number; limit: number; has_more: boolean}>(`${base}/materials/directory`, {params: {q, offset}}),
  lots: () => client.get<MaterialLot[]>(`${base}/materials/lots`),
  lot: (id: number) => client.get<MaterialLotDetail>(`${base}/materials/lots/${id}`),
  createLot: (data: unknown) => client.post<MaterialLot>(`${base}/materials/lots`, data),
  linkMaterial: (serial: string, data: unknown) => client.post<UnitDetail>(`${base}/units/${encodeURIComponent(serial)}/materials`, data),
}
