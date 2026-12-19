import { Tag } from 'antd'
import ListPage from '../../components/common/ListPage'
import { rawMaterialApi } from '../../api/modules'

const columns = [
  { title: '编码', dataIndex: '编码', width: 130, fixed: 'left' as const },
  { title: '名称', dataIndex: '名称', width: 200, ellipsis: true },
  { title: '规格型号', dataIndex: '规格型号', width: 200, ellipsis: true },
  { title: '物料属性', dataIndex: '物料属性', width: 90 },
  { title: '基本单位', dataIndex: '基本单位', width: 80, align: 'center' as const },
  {
    title: '数据状态',
    dataIndex: '数据状态',
    width: 90,
    align: 'center' as const,
    render: (val: string) => {
      const color = val === '已审核' ? 'green' : val === '暂存' ? 'orange' : 'default'
      return <Tag color={color}>{val || '-'}</Tag>
    },
  },
  {
    title: '禁用状态',
    dataIndex: '禁用状态',
    width: 90,
    align: 'center' as const,
    render: (val: string) => (
      <Tag color={val === '是' ? 'red' : 'default'}>{val || '-'}</Tag>
    ),
  },
  {
    title: '已使用',
    dataIndex: '已使用',
    width: 80,
    align: 'center' as const,
    render: (val: string) => (
      <Tag color={val === '是' ? 'blue' : 'default'}>{val || '-'}</Tag>
    ),
  },
]

export default function RawMaterialList() {
  return (
    <ListPage
      title="物料原料"
      breadcrumb={['基础资料', '物料原料']}
      api={rawMaterialApi}
      columns={columns}
      statusField=""
      statusOptions={[]}
    />
  )
}
