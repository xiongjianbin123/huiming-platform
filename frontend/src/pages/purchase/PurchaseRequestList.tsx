import ListPage from '../../components/common/ListPage'
import StatusTag from '../../components/common/StatusTag'
import { purchaseRequestApi } from '../../api/modules'

const columns = [
  { title: '采购申请单号', dataIndex: '采购申请单号', width: 160, fixed: 'left' as const },
  { title: '采购员', dataIndex: '采购员', width: 90 },
  { title: '物料编码', dataIndex: '物料编码', width: 120 },
  { title: '物料名称', dataIndex: '物料名称', width: 220, ellipsis: true },
  { title: '申请数量', dataIndex: '申请数量', width: 100, align: 'right' as const },
  { title: '状态', dataIndex: '单据状态', width: 90, render: (v: string) => <StatusTag status={v} /> },
  { title: '创建人', dataIndex: '创建人', width: 80 },
  { title: '创建日期', dataIndex: '创建日期', width: 110 },
  { title: '备注', dataIndex: '采购员备注', width: 180, ellipsis: true },
]

export default function PurchaseRequestList() {
  return (
    <ListPage
      title="采购申请单"
      breadcrumb={['采购管理', '采购申请单']}
      api={purchaseRequestApi}
      columns={columns}
    />
  )
}
