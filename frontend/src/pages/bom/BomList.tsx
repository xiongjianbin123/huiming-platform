import ListPage from '../../components/common/ListPage'
import { bomApi } from '../../api/modules'

const columns = [
  { title: '生产产品编码', dataIndex: '生产产品编码', width: 140, fixed: 'left' as const },
  { title: '生产产品名称', dataIndex: '生产产品名称', width: 200, ellipsis: true },
  { title: '物料编码', dataIndex: '物料编码', width: 120 },
  { title: '物料名称', dataIndex: '物料名称', width: 200, ellipsis: true },
  { title: '规格型号', dataIndex: '规格型号', width: 160, ellipsis: true },
  { title: '单位', dataIndex: '单位', width: 60 },
  { title: '用量', dataIndex: '用量', width: 90, align: 'right' as const },
  { title: '损耗率(%)', dataIndex: '损耗率', width: 100, align: 'right' as const },
  { title: '开始日期', dataIndex: '开始日期', width: 110 },
  { title: '结束日期', dataIndex: '结束日期', width: 110 },
  { title: '创建人', dataIndex: '创建人', width: 80 },
]

export default function BomList() {
  return (
    <ListPage
      title="物料清单BOM"
      breadcrumb={['基础资料', '物料清单BOM']}
      api={bomApi}
      columns={columns}
      statusField="生产产品编码"
      statusOptions={[]}
    />
  )
}
