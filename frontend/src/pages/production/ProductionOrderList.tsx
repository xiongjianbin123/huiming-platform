import { Button, Space, Popconfirm, message } from 'antd'
import { useState } from 'react'
import {useSearchParams} from 'react-router-dom'
import OrderJourney from './OrderJourney'
import BomCheckModal from './BomCheckModal'
import MaterialCoordination from './MaterialCoordination'
import ListPage from '../../components/common/ListPage'
import StatusTag from '../../components/common/StatusTag'
import { productionOrderApi } from '../../api/modules'

const columns = [
  { title: '生产订单号', dataIndex: '生产订单号', width: 150, fixed: 'left' as const },
  { title: '产品编码', dataIndex: '产品编码', width: 120 },
  { title: '产品名称', dataIndex: '产品名称', width: 200, ellipsis: true },
  { title: '规格型号', dataIndex: '规格型号', width: 150, ellipsis: true },
  { title: '订单数量', dataIndex: '订单数量', width: 100, align: 'right' as const },
  { title: '计划开始', dataIndex: '计划开始日期', width: 110 },
  { title: '计划完成', dataIndex: '计划完成日期', width: 110 },
  { title: '实际开始', dataIndex: '实际开始日期', width: 110 },
  { title: '实际完成', dataIndex: '实际完成日期', width: 110 },
  { title: '状态', dataIndex: '生产状态', width: 90, render: (v: string) => <StatusTag status={v} /> },
  { title: '创建人', dataIndex: '创建人', width: 80 },
]

export default function ProductionOrderList() {
  const [bomModal, setBomModal] = useState<{ id: number; name: string } | null>(null)
  const [params,setParams]=useSearchParams()
  const rawJourney=params.get('journey')||''
  const journey=/^[1-9]\d*$/.test(rawJourney)&&Number.isSafeInteger(Number(rawJourney))?Number(rawJourney):null
  const setJourney=(id:number|null)=>setParams(previous=>{const next=new URLSearchParams(previous);if(id===null)next.delete('journey');else next.set('journey',String(id));return next})
  const [coordination, setCoordination] = useState(false)

  const actionButtons = (record: Record<string, unknown>, reload: () => void) => (
    <Space size={0}><Button type="link" size="small" onClick={()=>setJourney(record.id as number)}>订单全过程</Button>
      <Button type="link" size="small" onClick={() => setBomModal({ id: record.id as number, name: record.产品名称 as string })}>
        BOM检查
      </Button>
      {record.生产状态 === '待生产' && (
        <Popconfirm title="确认开始生产？" onConfirm={async () => {
          try { await productionOrderApi.audit(record.id as number); message.success('已开始生产'); reload() } catch { /* The shared API client displays the error. */ }
        }}>
          <Button type="link" size="small">开始生产</Button>
        </Popconfirm>
      )}
    </Space>
  )

  return (
    <>
      <section className="coordination-entry" aria-label="订单物料协同入口"><div><h2>订单物料协同</h2><p>查看共享物料缺口，调整优先顺序试算，核对 ERP 与 WMS 库存依据。</p></div><Button onClick={() => setCoordination(true)}>打开协同分析</Button></section>
      <ListPage
        title="生产订单"
        breadcrumb={['生产管理', '生产订单']}
        api={productionOrderApi}
        columns={columns}
        statusField="生产状态"
        statusOptions={['待生产', '生产中', '已完成', '已关闭']}
        actionButtons={actionButtons}
      />
      {journey!==null&&<OrderJourney id={journey} onClose={()=>setJourney(null)}/>}
      {bomModal && (
        <BomCheckModal key={bomModal.id} orderId={bomModal.id} productName={bomModal.name} onClose={() => setBomModal(null)} />
      )}
      {coordination && <MaterialCoordination onClose={() => setCoordination(false)} onBom={(id, name) => { setCoordination(false); setBomModal({ id, name }) }} />}
    </>
  )
}
