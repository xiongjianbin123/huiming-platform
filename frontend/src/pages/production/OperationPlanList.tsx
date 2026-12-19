import ListPage from '../../components/common/ListPage'
import StatusTag from '../../components/common/StatusTag'
import { operationPlanApi } from '../../api/modules'

const columns = [
  { title: '工序计划号', dataIndex: '工序计划号', width: 150, fixed: 'left' as const },
  { title: '生产订单号', dataIndex: '生产订单号', width: 150 },
  { title: '工序号', dataIndex: '工序号', width: 90 },
  { title: '工序名称', dataIndex: '工序名称', width: 130 },
  { title: '工位名称', dataIndex: '工位名称', width: 120 },
  { title: '设备名称', dataIndex: '设备名称', width: 120 },
  { title: '计划工时', dataIndex: '计划工时', width: 100, align: 'right' as const },
  { title: '计划开始', dataIndex: '计划开始日期', width: 110 },
  { title: '计划完成', dataIndex: '计划完成日期', width: 110 },
  { title: '工序成本', dataIndex: '工序成本', width: 100, align: 'right' as const },
  { title: '优先级', dataIndex: '优先级', width: 80 },
  { title: '状态', dataIndex: '工序状态', width: 90, render: (v: string) => <StatusTag status={v} /> },
]

export default function OperationPlanList() {
  return (
    <ListPage
      title="工序计划"
      breadcrumb={['生产管理', '工序计划']}
      api={operationPlanApi}
      columns={columns}
      statusField="工序状态"
      statusOptions={['待执行', '执行中', '已完成']}
    />
  )
}
