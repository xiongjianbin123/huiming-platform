import client from '../../api/client'
import type {FactoryEquipment} from '../../api/manufacturing'
import type {SignalAssessment,SignalEquipment} from './signalTypes'
import type {ManufacturingTask,TaskQueue} from './taskTypes'
import type {ToolItem} from './toolingTypes'
export interface EquipmentRow {
 equipment:FactoryEquipment;zone_name:string;process_name:string;assessment:SignalAssessment;
 work_count:number|null;overdue_work:number|null;tooling_count:number|null;tooling_attention:number|null;monitoring_count:number|null;
}
export interface EquipmentBoard {
 items:EquipmentRow[];origin:string;checked_at:string;basis:string;
 sources:Record<string,{state:string;problem:string}>;work_scopes:TaskQueue['scopes'];work_problems:TaskQueue['problems'];unbound_readable_work:number|null;
 viewer:{username:string;is_admin:boolean};
 selected:null|{equipment_id:string;row:EquipmentRow;current:SignalEquipment|null;checked_at:string;work:ManufacturingTask[];work_total:number|null;readable_work_total:number;offset:number;has_more:boolean;work_by_kind:Record<string,number>|null;
 tooling:Pick<ToolItem,'id'|'code'|'title'|'physical_serial'|'status'|'analysis'>[];readable_tooling_total:number;
 monitoring:{id:number;name:string;href:string}[];readable_monitoring_total:number;
 calibration:null|{task_id:number;certificate:string;valid_from:string;valid_until:string;reviewer:string;submitted_by:string;reviewed_at:string;independent_review:boolean;status:string}};
}
export const equipmentBoardApi={read:(params:{origin:string;q:string;category:string;zone:string;equipment:string;offset:number})=>client.get<EquipmentBoard>('/api/manufacturing/equipment-board',{params})}
