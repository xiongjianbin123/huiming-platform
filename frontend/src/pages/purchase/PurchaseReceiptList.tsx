import { useState } from 'react'
import { Button,Space } from 'antd'
import StockDocumentModal from '../inventory/StockDocumentModal'
import StockDocumentAction from '../inventory/StockDocumentAction'
import type { DocumentAction } from '../inventory/StockDocumentAction'
import ListPage from '../../components/common/ListPage'
import StatusTag from '../../components/common/StatusTag'
import { purchaseReceiptApi } from '../../api/modules'

const columns = [
  { title: '采购入库单号', dataIndex: '采购入库单号', width: 160, fixed: 'left' as const },
  { title: '物料编码', dataIndex: '物料编码', width: 120 },
  { title: '物料名称', dataIndex: '物料名称', width: 220, ellipsis: true },
  { title: '规格型号', dataIndex: '规格型号', width: 180, ellipsis: true },
  { title: '收货数量', dataIndex: '收货数量', width: 100, align: 'right' as const },
  { title: '合格数量', dataIndex: '合格数量', width: 100, align: 'right' as const },
  { title: '不合格数量', dataIndex: '不合格数量', width: 110, align: 'right' as const },
  { title: '采购单号', dataIndex: '采购单号', width: 140 },
  { title: '状态', dataIndex: '单据状态', width: 90, render: (v: string) => <StatusTag status={v} /> },
  { title: '创建人', dataIndex: '创建人', width: 80 },
  { title: '创建日期', dataIndex: '创建日期', width: 110 },
]

export default function PurchaseReceiptList() {
  const [selected,setSelected]=useState<{id:number;reload:()=>void}|null>(null)
  const [action,setAction]=useState<{type:DocumentAction;id?:number;reload:()=>void}|null>(null)
  const [revision,setRevision]=useState(0)
  const actions=(row:Record<string,unknown>,reload:()=>void)=><Space wrap size={0}><Button type="link" size="small" onClick={()=>setSelected({id:row.id as number,reload})}>原单 / 回执</Button>{row.单据状态==='草稿'&&<><Button type="link" size="small" onClick={()=>setAction({type:'edit',id:row.id as number,reload})}>修改</Button><Button type="link" size="small" onClick={()=>setAction({type:'audit',id:row.id as number,reload})}>审核</Button><Button type="link" size="small" danger onClick={()=>setAction({type:'void',id:row.id as number,reload})}>作废</Button></>}{row.单据状态==='已审核'&&<Button type="link" size="small" onClick={()=>setAction({type:'un_audit',id:row.id as number,reload})}>撤回审核</Button>}</Space>

  return (
    <>
    <ListPage
      key={revision}
      title="采购入库单"
      breadcrumb={['采购管理', '采购入库单']}
      api={purchaseReceiptApi}
      columns={columns}
      statusOptions={['草稿', '已审核', '已确认', '已作废']}
      actionButtons={actions}
      onNew={()=>setAction({type:'create',reload:()=>setRevision(v=>v+1)})}
    />
    {selected&&<StockDocumentModal kind="purchase" id={selected.id} onClose={()=>setSelected(null)} onDone={selected.reload}/>}
    {action&&<StockDocumentAction key={`${action.type}:${action.id??'new'}`} kind="purchase" action={action.type} id={action.id} onClose={()=>setAction(null)} onDone={action.reload}/>}
    </>
  )
}
