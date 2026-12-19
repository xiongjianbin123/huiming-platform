import { Progress } from 'antd'
import ListPage from '../../components/common/ListPage'
import StatusTag from '../../components/common/StatusTag'
import { operationReportApi } from '../../api/modules'

const columns = [
  { title: '汇报单号', dataIndex: '汇报单号', width: 150, fixed: 'left' as const },
  { title: '生产订单号', dataIndex: '生产订单号', width: 150 },
  { title: '工序计划号', dataIndex: '工序计划号', width: 150 },
  { title: '工序名称', dataIndex: '工序名称', width: 130 },
  { title: '汇报人员', dataIndex: '汇报人员', width: 90 },
  { title: '实际工时', dataIndex: '实际工时', width: 100, align: 'right' as const },
  { title: '合格数量', dataIndex: '合格数量', width: 100, align: 'right' as const },
  { title: '不合格数量', dataIndex: '不合格数量', width: 110, align: 'right' as const },
  {
    title: '完成进度',
    dataIndex: '完成进度',
    width: 140,
    render: (v: number) => v != null ? <Progress percent={Number(v)} size="small" strokeColor="#1664FF" /> : '-',
  },
  { title: '状态', dataIndex: '工序状态', width: 90, render: (v: string) => <StatusTag status={v} /> },
  { title: '创建日期', dataIndex: '创建日期', width: 110 },
]

export default function OperationReportList() {
  return (
    <ListPage
      title="工序汇报"
      breadcrumb={['生产管理', '工序汇报']}
      api={operationReportApi}
      columns={columns}
      statusField="工序状态"
      statusOptions={['待执行', '执行中', '已完成']}
    />
  )
}
