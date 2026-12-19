import { useState } from 'react'
import { Button,Space } from 'antd'
import StockDocumentModal from './StockDocumentModal'
import StockDocumentAction from './StockDocumentAction'
import type { DocumentAction } from './StockDocumentAction'
import ListPage from '../../components/common/ListPage'
import StatusTag from '../../components/common/StatusTag'
import { finishedReceiptApi } from '../../api/modules'

const columns = [
  { title: '成品入库单号', dataIndex: '成品入库单号', width: 160, fixed: 'left' as const },
  { title: '生产订单号', dataIndex: '生产订单号', width: 150 },
  { title: '产品编码', dataIndex: '产品编码', width: 120 },
  { title: '产品名称', dataIndex: '产品名称', width: 200, ellipsis: true },
  { title: '规格型号', dataIndex: '规格型号', width: 160, ellipsis: true },
  { title: '入库数量', dataIndex: '入库数量', width: 100, align: 'right' as const },
  { title: '合格数量', dataIndex: '合格数量', width: 100, align: 'right' as const },
  { title: '不合格数量', dataIndex: '不合格数量', width: 110, align: 'right' as const },
  { title: '仓库', dataIndex: '仓库名称', width: 120 },
  { title: '状态', dataIndex: '单据状态', width: 90, render: (v: string) => <StatusTag status={v} /> },
  { title: '创建人', dataIndex: '创建人', width: 80 },
  { title: '创建日期', dataIndex: '创建日期', width: 110 },
]

export default function FinishedGoodsReceiptList() {
  const [selected,setSelected]=useState<{id:number;reload:()=>void}|null>(null)
  const [action,setAction]=useState<{type:DocumentAction;id?:number;reload:()=>void}|null>(null)
  const [revision,setRevision]=useState(0)
  const actions=(row:Record<string,unknown>,reload:()=>void)=><Space wrap size={0}><Button type="link" size="small" onClick={()=>setSelected({id:row.id as number,reload})}>原单 / 回执</Button>{row.单据状态==='草稿'&&<><Button type="link" size="small" onClick={()=>setAction({type:'edit',id:row.id as number,reload})}>修改</Button><Button type="link" size="small" onClick={()=>setAction({type:'audit',id:row.id as number,reload})}>审核</Button><Button type="link" size="small" danger onClick={()=>setAction({type:'void',id:row.id as number,reload})}>作废</Button></>}{row.单据状态==='已审核'&&<Button type="link" size="small" onClick={()=>setAction({type:'un_audit',id:row.id as number,reload})}>撤回审核</Button>}</Space>

  return (
    <>
    <ListPage
      key={revision}
      title="成品入库单"
      breadcrumb={['库存管理', '成品入库单']}
      api={finishedReceiptApi}
      columns={columns}
      statusOptions={['草稿', '已审核', '已确认', '已作废']}
      actionButtons={actions}
      onNew={()=>setAction({type:'create',reload:()=>setRevision(v=>v+1)})}
    />
    {selected&&<StockDocumentModal kind="finished" id={selected.id} onClose={()=>setSelected(null)} onDone={selected.reload}/>}
    {action&&<StockDocumentAction key={`${action.type}:${action.id??'new'}`} kind="finished" action={action.type} id={action.id} onClose={()=>setAction(null)} onDone={action.reload}/>}
    </>
  )
}
