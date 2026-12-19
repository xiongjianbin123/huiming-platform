import { lazy,Suspense,useState } from 'react'
import {getUser} from '../../api/wmsAuthStorage'
const ShipmentDialog=lazy(()=>import('./ShipmentWorkbench').then(m=>({default:m.ShipmentDialog})))
import { Button,Space } from 'antd'
import StockDocumentModal from './StockDocumentModal'
import StockDocumentAction from './StockDocumentAction'
import type { DocumentAction } from './StockDocumentAction'
import ListPage from '../../components/common/ListPage'
import StatusTag from '../../components/common/StatusTag'
import { dispatchApi } from '../../api/modules'

const columns = [
  { title: '出库单号', dataIndex: '出库单号', width: 150, fixed: 'left' as const },
  { title: '客户名称', dataIndex: '客户名称', width: 200, ellipsis: true },
  { title: '物料编码', dataIndex: '物料编码', width: 120 },
  { title: '物料名称', dataIndex: '物料名称', width: 200, ellipsis: true },
  { title: '规格型号', dataIndex: '规格型号', width: 160, ellipsis: true },
  { title: '出库数量', dataIndex: '出库数量', width: 100, align: 'right' as const },
  { title: '仓库', dataIndex: '仓库名称', width: 120 },
  { title: '关联预测单', dataIndex: '关联预测单号', width: 140 },
  { title: '状态', dataIndex: '单据状态', width: 90, render: (v: string) => <StatusTag status={v} /> },
  { title: '创建人', dataIndex: '创建人', width: 80 },
  { title: '创建日期', dataIndex: '创建日期', width: 110 },
]

export default function DispatchList() {
  const [selected,setSelected]=useState<{id:number;reload:()=>void}|null>(null)
  const [action,setAction]=useState<{type:DocumentAction;id?:number;reload:()=>void}|null>(null)
  const [revision,setRevision]=useState(0)
  const [packing,setPacking]=useState<number|null>(null)
  const actions=(row:Record<string,unknown>,reload:()=>void)=><Space wrap size={0}><Button type="link" size="small" onClick={()=>setSelected({id:row.id as number,reload})}>原单 / 回执</Button>{getUser()?.isAdmin&&<Button type="link" size="small" onClick={()=>setPacking(row.id as number)}>装箱 / 逐件交付</Button>}{row.单据状态==='草稿'&&<><Button type="link" size="small" onClick={()=>setAction({type:'edit',id:row.id as number,reload})}>修改</Button><Button type="link" size="small" onClick={()=>setAction({type:'audit',id:row.id as number,reload})}>审核</Button><Button type="link" size="small" danger onClick={()=>setAction({type:'void',id:row.id as number,reload})}>作废</Button></>}{row.单据状态==='已审核'&&<Button type="link" size="small" onClick={()=>setAction({type:'un_audit',id:row.id as number,reload})}>撤回审核</Button>}</Space>

  return (
    <>
    <ListPage
      key={revision}
      title="出库单"
      breadcrumb={['库存管理', '出库单']}
      api={dispatchApi}
      columns={columns}
      statusOptions={['草稿', '已审核', '已确认', '已作废']}
      actionButtons={actions}
      onNew={()=>setAction({type:'create',reload:()=>setRevision(v=>v+1)})}
    />
    {packing!==null&&<Suspense fallback={null}><ShipmentDialog dispatchId={packing} onClose={()=>setPacking(null)}/></Suspense>}
    {selected&&<StockDocumentModal kind="dispatch" id={selected.id} onClose={()=>setSelected(null)} onDone={selected.reload}/>}
    {action&&<StockDocumentAction key={`${action.type}:${action.id??'new'}`} kind="dispatch" action={action.type} id={action.id} onClose={()=>setAction(null)} onDone={action.reload}/>}
    </>
  )
}
