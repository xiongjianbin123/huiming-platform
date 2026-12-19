import ListPage from '../../components/common/ListPage'
import StatusTag from '../../components/common/StatusTag'
import { forecastApi } from '../../api/modules'

const columns = [
  { title: '单据编号', dataIndex: '单据编号', width: 150, fixed: 'left' as const },
  { title: '单据类型', dataIndex: '单据类型', width: 110 },
  { title: '日期', dataIndex: '日期', width: 110 },
  { title: '客户名称', dataIndex: '客户名称', width: 200, ellipsis: true },
  { title: '物料编码', dataIndex: '物料编码', width: 120 },
  { title: '物料名称', dataIndex: '物料名称', width: 200, ellipsis: true },
  { title: '规格型号', dataIndex: '规格型号', width: 180, ellipsis: true },
  { title: '单位', dataIndex: '单位', width: 60 },
  { title: '数量', dataIndex: '数量', width: 90, align: 'right' as const },
  { title: '预测开始', dataIndex: '预测开始日期', width: 110 },
  { title: '预测结束', dataIndex: '预测结束日期', width: 110 },
  { title: '状态', dataIndex: '单据状态', width: 90, render: (v: string) => <StatusTag status={v} /> },
  { title: '创建人', dataIndex: '创建人', width: 80 },
]

export default function ForecastList() {
  return (
    <ListPage
      title="预测单"
      breadcrumb={['销售管理', '预测单']}
      api={forecastApi}
      columns={columns}
      statusOptions={['草稿', '已审核', '已关闭']}
    />
  )
}
