import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Card, Table, Tag, Select, Space, Button, Typography, Pagination } from 'antd'
import { ReloadOutlined } from '@ant-design/icons'
import { wmsObsoleteApi, wmsWarehouseApi, wmsProductApi } from '../../api/modules'

const { Title, Text } = Typography
const { Option } = Select

interface Warehouse { id: number; name: string }
interface ObsoleteItem {
  inventoryId: number
  product: { id: number; sku: string; name: string; unit: string; category?: string }
  warehouse: { id: number; name: string }
  quantity: number
  unitPrice?: number | null
  value: number
  lastMovementAt?: string | null
  idleDays: number
  level: 'attention' | 'warning' | 'high_risk'
}

const LEVEL_LABEL: Record<string, string> = {
  attention: '关注级', warning: '预警级', high_risk: '高风险级',
}
const LEVEL_COLOR: Record<string, string> = {
  attention: 'gold', warning: 'orange', high_risk: 'red',
}

export default function WmsObsolete() {
  const navigate = useNavigate()
  const [data, setData] = useState<ObsoleteItem[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(false)
  const [level, setLevel] = useState<string | undefined>(undefined)
  const [warehouseId, setWarehouseId] = useState<number | undefined>(undefined)
  const [category, setCategory] = useState<string | undefined>(undefined)
  const [warehouses, setWarehouses] = useState<Warehouse[]>([])
  const [categories, setCategories] = useState<string[]>([])

  useEffect(() => {
    wmsWarehouseApi.list().then(r => setWarehouses(r.data))
    wmsProductApi.categories().then(r => setCategories(r.data))
  }, [])

  const fetchData = async (p = page) => {
    setLoading(true)
    try {
      const res = await wmsObsoleteApi.list({ level, warehouse_id: warehouseId, category, page: p, page_size: 20 })
      setData(res.data.items)
      setTotal(res.data.total)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { setPage(1); fetchData(1) }, [level, warehouseId, category])

  const columns = [
    { title: '物料名称', dataIndex: ['product', 'name'], ellipsis: true },
    { title: '型号', dataIndex: ['product', 'sku'], width: 130, ellipsis: true },
    { title: '类别', dataIndex: ['product', 'category'], width: 110, render: (v: string) => v || '—' },
    { title: '仓库', dataIndex: ['warehouse', 'name'], width: 120 },
    { title: '在库数量', width: 90, align: 'center' as const, render: (_: unknown, r: ObsoleteItem) => `${r.quantity} ${r.product.unit}` },
    { title: '账面价值', width: 100, align: 'right' as const, render: (_: unknown, r: ObsoleteItem) => r.value > 0 ? `¥${r.value.toLocaleString('zh-CN', { maximumFractionDigits: 0 })}` : '—' },
    {
      title: '最后出入库', width: 130, align: 'center' as const,
      render: (_: unknown, r: ObsoleteItem) => r.lastMovementAt ? new Date(r.lastMovementAt).toLocaleDateString('zh-CN') : '—',
    },
    { title: '闲置天数', dataIndex: 'idleDays', width: 90, align: 'center' as const },
    {
      title: '呆滞级别', width: 100, align: 'center' as const,
      render: (_: unknown, r: ObsoleteItem) => <Tag color={LEVEL_COLOR[r.level]}>{LEVEL_LABEL[r.level]}</Tag>,
    },
    {
      title: '操作', width: 130,
      render: (_: unknown, r: ObsoleteItem) => (
        <Button size="small" type="link" onClick={() => navigate(`/wms/writeoff?productId=${r.product.id}&warehouseId=${r.warehouse.id}`)}>
          发起报废/损耗
        </Button>
      ),
    },
  ]

  return (
    <div style={{ padding: 24 }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={5} style={{ margin: 0 }}>呆滞物料</Title>
        <div style={{ color: '#999', fontSize: 12 }}>WMS系统 / 呆滞物料</div>
      </div>

      <Card size="small">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
          <Space wrap>
            <Select placeholder="全部级别" style={{ width: 130 }} allowClear value={level} onChange={setLevel}>
              <Option value="attention">关注级</Option>
              <Option value="warning">预警级</Option>
              <Option value="high_risk">高风险级</Option>
            </Select>
            <Select placeholder="全部仓库" style={{ width: 140 }} allowClear value={warehouseId} onChange={setWarehouseId}>
              {warehouses.map(w => <Option key={w.id} value={w.id}>{w.name}</Option>)}
            </Select>
            <Select placeholder="全部类别" style={{ width: 140 }} allowClear value={category} onChange={setCategory}>
              {categories.map(c => <Option key={c} value={c}>{c}</Option>)}
            </Select>
          </Space>
          <Button icon={<ReloadOutlined />} onClick={() => fetchData(page)}>刷新</Button>
        </div>

        <Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 8 }}>
          闲置超过 3 个月的在库物料，按闲置时长分为关注级（3~6个月）、预警级（6~12个月）、高风险级（12个月以上）。
        </Text>

        <Table
          dataSource={data} columns={columns} rowKey="inventoryId" loading={loading}
          size="small" pagination={false}
        />
        <div style={{ marginTop: 12, display: 'flex', justifyContent: 'flex-end' }}>
          <Pagination current={page} total={total} pageSize={20}
            showTotal={t => `共 ${t} 条`}
            onChange={p => { setPage(p); fetchData(p) }} />
        </div>
      </Card>
    </div>
  )
}
