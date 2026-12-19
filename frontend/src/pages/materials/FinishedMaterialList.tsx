import { Tag } from 'antd'
import ListPage from '../../components/common/ListPage'
import { finishedMaterialApi } from '../../api/modules'

const columns = [
  { title: '编码', dataIndex: '编码', width: 80, fixed: 'left' as const },
  { title: '名称', dataIndex: '名称', width: 220, ellipsis: true },
  { title: '描述', dataIndex: '描述', width: 240, ellipsis: true, render: (v: string) => v || '-' },
  {
    title: '类别',
    dataIndex: '类别名称',
    width: 110,
    render: (val: string) => {
      const colorMap: Record<string, string> = {
        '半产品': 'blue',
        '成品': 'green',
        '外购设备': 'orange',
      }
      return <Tag color={colorMap[val] || 'default'}>{val || '-'}</Tag>
    },
  },
]

export default function FinishedMaterialList() {
  return (
    <ListPage
      title="物料成品"
      breadcrumb={['基础资料', '物料成品']}
      api={finishedMaterialApi}
      columns={columns}
      statusField=""
      statusOptions={[]}
    />
  )
}
