export type BridgeRuntime = {state:string;checked_at:string;cycle_started_at?:string|null;cycle_finished_at:string|null;interval_seconds:number;groups?:number|null;applied?:number|null;blocked?:number|null;error?:string|null}
export const operationLabels:Record<string,string>={all:'全部',blocked:'差异暂停',unknown:'原依据待核',stale:'申请已变化',review:'待独立核对',pending:'待接收',consistent:'两账一致',resolved:'已处理申请'}
export const runtimeLabels:Record<string,string>={running:'自动接收运行中',starting:'正在启动，尚未完成首轮',delayed:'检查进度超时',retrying:'本轮失败，等待重试',disabled:'自动接收已停用',stopped:'自动接收任务已停止',unknown:'自动接收状态未确认'}
export const bridgeTime=(value:string|null|undefined)=>value?new Date(value).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false}):'尚无本次启动后的完成记录'
