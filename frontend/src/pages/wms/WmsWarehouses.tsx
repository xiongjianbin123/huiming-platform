import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { Card, Table, Button, Tag, Space, Form, Input, Select, Drawer, Popconfirm, message, Typography, Switch } from 'antd'
import { PlusOutlined, SearchOutlined, ReloadOutlined, ArrowUpOutlined, ArrowDownOutlined } from '@ant-design/icons'
import { wmsWarehouseApi } from '../../api/modules'

const { Title } = Typography
const { Option } = Select

interface Warehouse {
  id: number
  code?: string
  name: string
  type?: string
  manager?: string
  phone?: string
  is_active: boolean
  remark?: string
  sort_order: number
}

const WAREHOUSE_TYPES = [
  '原料仓', '半成品仓', '成品仓', '备品仓', '设备仓', '危险品仓',
  '工厂设备固定资产', '维保类', '供货类', '烟酒类', '储能类',
  '其他',
]

export default function WmsWarehouses() {
  const navigate = useNavigate()
  const [data, setData] = useState<Warehouse[]>([])
  const [loading, setLoading] = useState(false)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [editRecord, setEditRecord] = useState<Warehouse | null>(null)
  const [searchForm] = Form.useForm()
  const [editForm] = Form.useForm()

  const fetchData = async (extra?: Record<string, unknown>) => {
    setLoading(true)
    try {
      const res = await wmsWarehouseApi.list(extra)
      setData(res.data)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { fetchData() }, [])

  const onSearch = () => {
    const vals = searchForm.getFieldsValue()
    fetchData({ search: vals.search, is_active: vals.is_active })
  }

  const onReset = () => { searchForm.resetFields(); fetchData() }

  const openCreate = () => { setEditRecord(null); editForm.resetFields(); editForm.setFieldsValue({ is_active: true }); setDrawerOpen(true) }
  const openEdit = (r: Warehouse) => { setEditRecord(r); editForm.setFieldsValue(r); setDrawerOpen(true) }

  const onSave = async () => {
    const vals = await editForm.validateFields()
    if (editRecord) {
      await wmsWarehouseApi.update(editRecord.id, vals)
      message.success('更新成功')
    } else {
      await wmsWarehouseApi.create(vals)
      message.success('创建成功')
    }
    setDrawerOpen(false)
    fetchData()
  }

  const onDelete = async (id: number) => {
    try {
      await wmsWarehouseApi.remove(id)
      message.success('删除成功')
      fetchData()
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } }
      message.error(err.response?.data?.detail || '删除失败')
    }
  }

  const isDefaultOrder = !searchForm.getFieldValue('search') && searchForm.getFieldValue('is_active') === undefined

  const moveRow = async (index: number, direction: -1 | 1) => {
    const target = index + direction
    if (target < 0 || target >= data.length) return
    const reordered = [...data]
    ;[reordered[index], reordered[target]] = [reordered[target], reordered[index]]
    setData(reordered)
    await wmsWarehouseApi.reorder(reordered.map(w => w.id))
  }

  const columns = [
    { title: '仓库编码', dataIndex: 'code', width: 110 },
    {
      title: '仓库名称', dataIndex: 'name', width: 150,
      render: (v: string, r: Warehouse) => (
        <a onClick={() => navigate(`/wms/inventory?warehouse_id=${r.id}`)}>{v}</a>
      ),
    },
    { title: '类型', dataIndex: 'type', width: 100 },
    { title: '管理员', dataIndex: 'manager', width: 90 },
    { title: '电话', dataIndex: 'phone', width: 120 },
    {
      title: '状态', dataIndex: 'is_active', width: 80, align: 'center' as const,
      render: (v: boolean) => <Tag color={v ? 'green' : 'red'}>{v ? '启用' : '停用'}</Tag>,
    },
    {
      title: '排序', width: 70, align: 'center' as const,
      render: (_: unknown, _record: Warehouse, index: number) => (
        isDefaultOrder ? (
          <Space size={0}>
            <Button size="small" type="text" icon={<ArrowUpOutlined />} disabled={index === 0} onClick={() => moveRow(index, -1)} />
            <Button size="small" type="text" icon={<ArrowDownOutlined />} disabled={index === data.length - 1} onClick={() => moveRow(index, 1)} />
          </Space>
        ) : null
      ),
    },
    {
      title: '操作', width: 120, fixed: 'right' as const,
      render: (_: unknown, r: Warehouse) => (
        <Space size={4}>
          <Button size="small" type="link" onClick={() => navigate(`/wms/inventory?warehouse_id=${r.id}`)}>查看库存</Button>
          <Button size="small" type="link" onClick={() => openEdit(r)}>编辑</Button>
          <Popconfirm title="确认删除？" onConfirm={() => onDelete(r.id)}>
            <Button size="small" type="link" danger>删除</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ]

  return (
    <div style={{ padding: 24 }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={5} style={{ margin: 0 }}>仓库管理</Title>
        <div style={{ color: '#999', fontSize: 12 }}>WMS系统 / 仓库管理</div>
      </div>

      <Card size="small" style={{ marginBottom: 12 }}>
        <Form form={searchForm} layout="inline">
          <Form.Item name="search">
            <Input placeholder="仓库名称/编码/管理员" style={{ width: 200 }} allowClear />
          </Form.Item>
          <Form.Item name="is_active">
            <Select placeholder="全部状态" style={{ width: 110 }} allowClear>
              <Option value={true}>启用</Option>
              <Option value={false}>停用</Option>
            </Select>
          </Form.Item>
          <Form.Item>
            <Space>
              <Button type="primary" icon={<SearchOutlined />} onClick={onSearch}>查询</Button>
              <Button icon={<ReloadOutlined />} onClick={onReset}>重置</Button>
              <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>新建</Button>
            </Space>
          </Form.Item>
        </Form>
      </Card>

      <Card size="small">
        <Table dataSource={data} columns={columns} rowKey="id" loading={loading}
          scroll={{ x: 800 }} size="small" pagination={{ showTotal: t => `共 ${t} 条` }} />
      </Card>

      <Drawer
        title={editRecord ? '编辑仓库' : '新建仓库'}
        open={drawerOpen} onClose={() => setDrawerOpen(false)} width={520}
        footer={
          <div style={{ textAlign: 'right' }}>
            <Space>
              <Button onClick={() => setDrawerOpen(false)}>取消</Button>
              <Button type="primary" onClick={onSave}>保存</Button>
            </Space>
          </div>
        }
      >
        <Form form={editForm} layout="vertical">
          <Form.Item name="name" label="仓库名称" rules={[{ required: true }]}>
            <Input placeholder="如 原料仓A" />
          </Form.Item>
          <Form.Item name="code" label="仓库编码">
            <Input placeholder="如 WH-01" />
          </Form.Item>
          <Form.Item name="type" label="仓库类型">
            <Select allowClear placeholder="请选择">
              {WAREHOUSE_TYPES.map(t => <Option key={t} value={t}>{t}</Option>)}
            </Select>
          </Form.Item>
          <Form.Item name="manager" label="管理员">
            <Input />
          </Form.Item>
          <Form.Item name="phone" label="联系电话">
            <Input />
          </Form.Item>
          <Form.Item name="is_active" label="启用状态" valuePropName="checked">
            <Switch checkedChildren="启用" unCheckedChildren="停用" />
          </Form.Item>
          <Form.Item name="remark" label="备注">
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Drawer>
    </div>
  )
}
