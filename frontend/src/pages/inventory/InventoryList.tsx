import {useState} from 'react'
import {Button} from 'antd'
import InventoryDisposition from './InventoryDisposition'
import InventoryCorrection from './InventoryCorrection'
import { Tag } from 'antd'
import ListPage from '../../components/common/ListPage'
import { inventoryApi } from '../../api/modules'
import { useSearchParams } from 'react-router-dom'
import InventoryReconciliation from './InventoryReconciliation'
import { ledgerQuantity } from './ledgerDisplay'
const inventoryReadApi = { list: inventoryApi.list }

const columns = [
  { title: '物料编码', dataIndex: '物料编码', width: 120, fixed: 'left' as const },
  { title: '物料名称', dataIndex: '物料名称', width: 220, ellipsis: true },
  { title: '规格型号', dataIndex: '规格型号', width: 180, ellipsis: true },
  { title: '单位', dataIndex: '单位', width: 60 },
  { title: '仓库', dataIndex: '仓库名称', width: 120 },
  { title: '库位', dataIndex: '库位', width: 100 },
  { title: '现有数量', dataIndex: '现有数量', width: 100, align: 'right' as const, render: (v: unknown) => <span style={{ fontWeight: 600 }}>{ledgerQuantity(v)}</span> },
  { title: '待入库', dataIndex: '待入库数量', width: 90, align: 'right' as const, render: ledgerQuantity },
  { title: '待出库', dataIndex: '待出库数量', width: 90, align: 'right' as const, render: ledgerQuantity },
  {
    title: '可用库存',
    dataIndex: '可用库存',
    width: 100,
    align: 'right' as const,
    render: (v: unknown) => (
      <Tag color={ledgerQuantity(v) === '待核实' ? 'warning' : 'default'}>{ledgerQuantity(v)}</Tag>
    ),
  },
  { title: '冻结数量', dataIndex: '冻结数量', width: 90, align: 'right' as const, render: ledgerQuantity },
  { title: '修改日期', dataIndex: '修改日期', width: 110 },
]

export default function InventoryList() {
  const [params] = useSearchParams()
  const [correction,setCorrection]=useState<{sourceId?:number;correctionId?:number;reload:()=>void}|null>(null)
  const [disposition,setDisposition]=useState<{sourceId?:number;reload:()=>void}|null>(null)
  const [revision,setRevision]=useState(0)
  const keyword = params.get('keyword') || ''
  return (
    <>
    <InventoryReconciliation /><div className="correction-entry"><div><strong>质量隔离与冻结处置</strong><p>冻结、解冻、退供与返工逐笔追溯，核对在途签收和回收复检。</p></div><Button onClick={()=>setDisposition({reload:()=>setRevision(v=>v+1)})}>查看处置申请</Button></div>
    <div className="correction-entry"><div><strong>账面更正与履历</strong><p>按原库存位置申请，独立核对后确认，保留前后数量与原单。</p></div><Button onClick={()=>setCorrection({reload:()=>setRevision(v=>v+1)})}>查看更正申请</Button></div>
    <ListPage
      key={`${keyword}:${revision}`}
      initialKeyword={keyword}
      title="即时库存"
      breadcrumb={['库存管理', '即时库存']}
      api={inventoryReadApi}
      actionButtons={(row,reload)=><><Button type="link" size="small" onClick={()=>setDisposition({sourceId:row.id as number,reload})}>冻结处置</Button><Button type="link" size="small" onClick={()=>setCorrection({sourceId:row.id as number,reload})}>更正申请</Button></>}
      columns={columns}
      statusField="仓库编码"
      statusOptions={[]}
    />
    {disposition&&<InventoryDisposition sourceId={disposition.sourceId} onClose={()=>setDisposition(null)} onDone={disposition.reload}/>}
    {correction&&<InventoryCorrection sourceId={correction.sourceId} correctionId={correction.correctionId} onClose={()=>setCorrection(null)} onDone={correction.reload}/>}
    </>
  )
}
