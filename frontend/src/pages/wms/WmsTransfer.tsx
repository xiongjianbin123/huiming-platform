import { useState, useEffect } from 'react'
import {
  Card, Table, Button, Tag, Space, Select, Input, Empty,
  Modal, message, Typography, Tabs, Pagination, Form, InputNumber
} from 'antd'
import { PlusOutlined, DeleteOutlined, CameraOutlined, SendOutlined, EditOutlined, SwapRightOutlined } from '@ant-design/icons'
import { wmsTransferApi, wmsWarehouseApi, wmsSerialApi, wmsProductApi, wmsInventoryApi } from '../../api/modules'
import { useScanner } from '../../hooks/useScanner'
import { getUser } from '../../api/wmsAuthStorage'
import ScannerModal from '../../components/scanner/ScannerModal'

const { Title, Text } = Typography
const { Option } = Select

interface Product { id: number; barcode?: string; sku: string; name: string; unit: string; enable_serial?: boolean }
interface Warehouse { id: number; name: string }
interface TransferItem { id: number; quantity: number; serialNo?: string; product: Product }
interface TransferOrder {
  id: number; orderNo: string; status: string
  fromWarehouse?: Warehouse; toWarehouse?: Warehouse
  operator?: string; createdByUserId?: number
  createdAt: string; submittedAt?: string; confirmedAt?: string
  items?: TransferItem[]; itemsCount?: number; remark?: string
}

const STATUS_COLOR: Record<string, string> = {
  draft: 'default', submitted: 'processing', confirmed: 'success', cancelled: 'error',
}
const STATUS_LABEL: Record<string, string> = {
  draft: '草稿', submitted: '待确认', confirmed: '已调拨', cancelled: '已作废',
}

export default function WmsTransfer() {
  const [activeTab, setActiveTab] = useState('work')
  const [warehouses, setWarehouses] = useState<Warehouse[]>([])
  const [fromWarehouseId, setFromWarehouseId] = useState<number | null>(null)
  const [toWarehouseId, setToWarehouseId] = useState<number | null>(null)
  const [currentOrder, setCurrentOrder] = useState<TransferOrder | null>(null)
  const [loading, setLoading] = useState(false)
  const [scannerOpen, setScannerOpen] = useState(false)
  const [scanInput, setScanInput] = useState('')

  const [manualVisible, setManualVisible] = useState(false)
  const [manualForm] = Form.useForm()
  const [manualLoading, setManualLoading] = useState(false)
  const [manualProducts, setManualProducts] = useState<Product[]>([])
  const [manualQtyMap, setManualQtyMap] = useState<Record<number, number>>({})

  const [history, setHistory] = useState<TransferOrder[]>([])
  const [historyTotal, setHistoryTotal] = useState(0)
  const [historyPage, setHistoryPage] = useState(1)
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historyStatus, setHistoryStatus] = useState('')
  const [detailOrder, setDetailOrder] = useState<TransferOrder | null>(null)
  const [detailVisible, setDetailVisible] = useState(false)

  useEffect(() => {
    wmsWarehouseApi.list().then(wRes => {
      const whs = wRes.data
      setWarehouses(whs)
      if (whs.length > 1) { setFromWarehouseId(whs[0].id); setToWarehouseId(whs[1].id) }
    })
  }, [])

  useScanner(async (code) => {
    if (activeTab !== 'work') return
    if (!currentOrder || currentOrder.status !== 'draft') return
    await handleScan(code)
  })

  const handleScan = async (code: string) => {
    if (!currentOrder) return
    try {
      const res = await wmsSerialApi.scan(code)
      const result = res.data
      let item
      if (result.type === 'product') {
        item = await wmsTransferApi.addItem(currentOrder.id, { barcode: code, quantity: 1 })
      } else {
        item = await wmsTransferApi.addItem(currentOrder.id, { serial_no: code })
      }
      const newItem = item.data
      setCurrentOrder(prev => prev ? { ...prev, items: [...(prev.items || []), newItem] } : prev)
      message.success({ content: `已添加: ${newItem.product.name}`, duration: 1.5 })
    } catch (e: unknown) {
      const err = e as { response?: { status?: number; data?: { detail?: string } } }
      if (err.response?.status === 404) {
        message.error(`未识别该条码/序列号: ${code}`)
      } else {
        message.error(err.response?.data?.detail || '扫码失败')
      }
    }
  }

  const submitScan = () => {
    if (!scanInput.trim()) return
    handleScan(scanInput.trim())
    setScanInput('')
  }

  const loadManualProducts = async (whId?: number | null) => {
    if (!whId) { setManualProducts([]); setManualQtyMap({}); return }
    const [prodRes, invRes] = await Promise.all([
      wmsProductApi.list({ page_size: 200 }),
      wmsInventoryApi.list({ warehouse_id: whId, page_size: 200 }),
    ])
    const qtyMap: Record<number, number> = {}
    for (const inv of invRes.data.items) qtyMap[inv.product.id] = inv.quantity
    const filtered = (prodRes.data.items as Product[]).filter(p => !p.enable_serial && (qtyMap[p.id] ?? 0) > 0)
    setManualProducts(filtered)
    setManualQtyMap(qtyMap)
  }

  const openManualAdd = async () => {
    manualForm.setFieldsValue({ quantity: 1 })
    await loadManualProducts(fromWarehouseId)
    setManualVisible(true)
  }

  const submitManualAdd = async () => {
    const vals = await manualForm.validateFields()
    setManualLoading(true)
    try {
      const item = await wmsTransferApi.addItem(currentOrder!.id, {
        product_id: vals.product_id, quantity: vals.quantity,
      })
      const newItem = item.data
      setCurrentOrder(prev => prev ? { ...prev, items: [...(prev.items || []), newItem] } : prev)
      message.success(`已添加: ${newItem.product.name}`)
      setManualVisible(false)
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } }
      message.error(err.response?.data?.detail || '添加失败')
    } finally {
      setManualLoading(false)
    }
  }

  const createOrder = async () => {
    if (!fromWarehouseId || !toWarehouseId) { message.warning('请选择调出、调入仓库'); return }
    if (fromWarehouseId === toWarehouseId) { message.warning('调出、调入仓库不能相同'); return }
    setLoading(true)
    try {
      const res = await wmsTransferApi.create(fromWarehouseId, toWarehouseId)
      setCurrentOrder({ ...res.data, items: [] })
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } }
      message.error(err.response?.data?.detail || '创建失败')
    } finally {
      setLoading(false)
    }
  }

  const removeItem = async (itemId: number) => {
    await wmsTransferApi.removeItem(currentOrder!.id, itemId)
    setCurrentOrder(prev => prev ? { ...prev, items: prev.items?.filter(i => i.id !== itemId) } : prev)
  }

  const submitOrder = () => {
    if (!currentOrder?.items?.length) { message.warning('调拨单为空'); return }
    Modal.confirm({
      title: '提交调拨单',
      content: '提交后需管理员确认才会正式扣减调出仓库、增加调入仓库库存，提交后不可再修改明细。',
      onOk: async () => {
        setLoading(true)
        try {
          await wmsTransferApi.submit(currentOrder.id)
          message.success('已提交，等待管理员确认')
          setCurrentOrder(null)
        } catch (e: unknown) {
          const err = e as { response?: { data?: { detail?: string } } }
          message.error(err.response?.data?.detail || '提交失败')
        } finally {
          setLoading(false)
        }
      },
    })
  }

  const cancelOrder = (target: TransferOrder, fromDetail = false) => {
    Modal.confirm({
      title: '作废调拨单',
      content: '作废后不产生任何库存变化。',
      onOk: async () => {
        try {
          await wmsTransferApi.cancel(target.id)
          message.success('已作废')
          if (fromDetail) setDetailVisible(false)
          if (currentOrder?.id === target.id) setCurrentOrder(null)
          fetchHistory()
        } catch (e: unknown) {
          const err = e as { response?: { data?: { detail?: string } } }
          message.error(err.response?.data?.detail || '操作失败')
        }
      },
    })
  }

  const confirmOrder = (target: TransferOrder) => {
    Modal.confirm({
      title: '确认调拨',
      content: '确认后将正式扣减调出仓库、增加调入仓库库存，此操作不可撤销。',
      onOk: async () => {
        try {
          await wmsTransferApi.confirm(target.id)
          message.success('已确认调拨')
          setDetailVisible(false)
          fetchHistory()
        } catch (e: unknown) {
          const err = e as { response?: { data?: { detail?: string } } }
          message.error(err.response?.data?.detail || '操作失败')
        }
      },
    })
  }

  const fetchHistory = async (p = historyPage) => {
    setHistoryLoading(true)
    try {
      const res = await wmsTransferApi.list({ status: historyStatus || undefined, page: p, page_size: 20 })
      setHistory(res.data.items)
      setHistoryTotal(res.data.total)
    } finally {
      setHistoryLoading(false)
    }
  }

  const onTabChange = (key: string) => {
    setActiveTab(key)
    if (key === 'history') fetchHistory()
  }

  const viewDetail = async (row: TransferOrder) => {
    setDetailVisible(true)
    const res = await wmsTransferApi.get(row.id)
    setDetailOrder(res.data)
  }

  const itemColumns = [
    { title: '#', key: 'index', width: 50, align: 'center' as const, render: (_: unknown, __: unknown, i: number) => i + 1 },
    {
      title: '条形码/序列号', width: 200,
      render: (_: unknown, r: TransferItem) => r.serialNo
        ? <><Tag color="orange" style={{ fontSize: 11 }}>序列号</Tag> {r.serialNo}</>
        : r.product.barcode || '—',
    },
    { title: '物料名称', dataIndex: ['product', 'name'], ellipsis: true },
    { title: '数量', width: 80, align: 'center' as const, render: (_: unknown, r: TransferItem) => `${r.quantity} ${r.product.unit}` },
    {
      title: '操作', width: 70, align: 'center' as const,
      render: (_: unknown, r: TransferItem) => (
        <Button size="small" type="link" danger icon={<DeleteOutlined />} onClick={() => removeItem(r.id)} />
      ),
    },
  ]

  const historyColumns = [
    { title: '调拨单号', dataIndex: 'orderNo', width: 160 },
    {
      title: '调出 → 调入', width: 220,
      render: (_: unknown, r: TransferOrder) => (
        <Space size={4}>
          <Text>{r.fromWarehouse?.name || '—'}</Text>
          <SwapRightOutlined style={{ color: '#999' }} />
          <Text>{r.toWarehouse?.name || '—'}</Text>
        </Space>
      ),
    },
    { title: '状态', dataIndex: 'status', width: 90, align: 'center' as const, render: (v: string) => <Tag color={STATUS_COLOR[v]}>{STATUS_LABEL[v]}</Tag> },
    { title: '明细数', dataIndex: 'itemsCount', width: 80, align: 'center' as const },
    { title: '操作人', dataIndex: 'operator', width: 90 },
    { title: '创建时间', dataIndex: 'createdAt', width: 160, render: (v: string) => new Date(v).toLocaleString('zh-CN') },
    { title: '操作', width: 80, render: (_: unknown, r: TransferOrder) => <Button size="small" type="link" onClick={() => viewDetail(r)}>详情</Button> },
  ]

  return (
    <div style={{ padding: 24 }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={5} style={{ margin: 0 }}>调拨单</Title>
        <div style={{ color: '#999', fontSize: 12 }}>WMS系统 / 调拨单</div>
      </div>

      <Card size="small">
        <Tabs activeKey={activeTab} onChange={onTabChange} items={[
          { key: 'work', label: '调拨作业' },
          { key: 'history', label: '调拨历史' },
        ]} />

        {activeTab === 'work' && (
          <>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
              {!currentOrder ? (
                <>
                  <Select value={fromWarehouseId} onChange={setFromWarehouseId} placeholder="调出仓库" style={{ width: 180 }}>
                    {warehouses.filter(w => w.id !== toWarehouseId).map(w => <Option key={w.id} value={w.id}>{w.name}</Option>)}
                  </Select>
                  <SwapRightOutlined style={{ color: '#999' }} />
                  <Select value={toWarehouseId} onChange={setToWarehouseId} placeholder="调入仓库" style={{ width: 180 }}>
                    {warehouses.filter(w => w.id !== fromWarehouseId).map(w => <Option key={w.id} value={w.id}>{w.name}</Option>)}
                  </Select>
                  <Button type="primary" icon={<PlusOutlined />} loading={loading} onClick={createOrder}>
                    新建调拨单
                  </Button>
                </>
              ) : (
                <>
                  <Tag color="blue" style={{ fontSize: 14, padding: '4px 12px' }}>{currentOrder.orderNo}</Tag>
                  <Space size={4}>
                    <Text>{currentOrder.fromWarehouse?.name}</Text>
                    <SwapRightOutlined style={{ color: '#999' }} />
                    <Text>{currentOrder.toWarehouse?.name}</Text>
                  </Space>
                  <Input
                    placeholder="扫描或输入条码/序列号后回车"
                    style={{ width: 220 }}
                    value={scanInput}
                    onChange={e => setScanInput(e.target.value)}
                    onPressEnter={submitScan}
                  />
                  <Button icon={<CameraOutlined />} onClick={() => setScannerOpen(true)}>摄像头扫码</Button>
                  <Button icon={<EditOutlined />} onClick={openManualAdd}>手动添加</Button>
                  <Button type="primary" style={{ background: '#ff7a00' }} loading={loading}
                    icon={<SendOutlined />} onClick={submitOrder}>
                    提交调拨（{currentOrder.items?.length || 0} 条）
                  </Button>
                  <Button danger onClick={() => cancelOrder(currentOrder)}>作废</Button>
                </>
              )}
            </div>

            {!currentOrder ? (
              <Empty description="选择调出、调入仓库并新建调拨单" style={{ marginTop: 40 }} />
            ) : (
              <Table dataSource={currentOrder.items || []} columns={itemColumns}
                rowKey="id" size="small" pagination={false} />
            )}
          </>
        )}

        {activeTab === 'history' && (
          <>
            <div style={{ display: 'flex', gap: 12, marginBottom: 12 }}>
              <Select value={historyStatus || undefined} onChange={v => { setHistoryStatus(v || ''); setHistoryPage(1); fetchHistory(1) }}
                placeholder="全部状态" style={{ width: 130 }} allowClear>
                <Option value="draft">草稿</Option>
                <Option value="submitted">待确认</Option>
                <Option value="confirmed">已调拨</Option>
                <Option value="cancelled">已作废</Option>
              </Select>
              <Button onClick={() => fetchHistory()}>刷新</Button>
            </div>
            <Table dataSource={history} columns={historyColumns} rowKey="id" loading={historyLoading}
              size="small" pagination={false} />
            <div style={{ marginTop: 12, display: 'flex', justifyContent: 'flex-end' }}>
              <Pagination current={historyPage} total={historyTotal} pageSize={20}
                showTotal={t => `共 ${t} 条`}
                onChange={p => { setHistoryPage(p); fetchHistory(p) }} />
            </div>
          </>
        )}
      </Card>

      <Modal title="调拨单详情" open={detailVisible} onCancel={() => setDetailVisible(false)}
        footer={null} width={760}>
        {detailOrder && (
          <>
            <Space style={{ marginBottom: 12 }} wrap>
              <Text>单号：<Text strong>{detailOrder.orderNo}</Text></Text>
              <Tag color={STATUS_COLOR[detailOrder.status]}>{STATUS_LABEL[detailOrder.status]}</Tag>
              <Space size={4}>
                <Text>{detailOrder.fromWarehouse?.name}</Text>
                <SwapRightOutlined style={{ color: '#999' }} />
                <Text>{detailOrder.toWarehouse?.name}</Text>
              </Space>
              <Text>操作人：{detailOrder.operator || '—'}</Text>
            </Space>

            <Table
              dataSource={detailOrder.items || []}
              columns={[
                { title: '条形码/序列号', width: 200, render: (_: unknown, r: TransferItem) => r.serialNo ? <><Tag color="orange" style={{ fontSize: 11 }}>序列号</Tag> {r.serialNo}</> : r.product.barcode || '—' },
                { title: '物料名称', dataIndex: ['product', 'name'] },
                { title: '数量', width: 80, align: 'center' as const, render: (_: unknown, r: TransferItem) => `${r.quantity} ${r.product.unit}` },
              ]}
              rowKey="id" size="small" pagination={false}
            />

            <div style={{ marginTop: 16, textAlign: 'right' }}>
              <Space>
                {(detailOrder.status === 'draft' || detailOrder.status === 'submitted') &&
                  (getUser()?.isAdmin || getUser()?.id === detailOrder.createdByUserId) && (
                    <Button danger onClick={() => cancelOrder(detailOrder, true)}>作废</Button>
                  )}
                {detailOrder.status === 'submitted' && getUser()?.isAdmin && (
                  <Button type="primary" onClick={() => confirmOrder(detailOrder)}>确认调拨</Button>
                )}
              </Space>
            </div>
          </>
        )}
      </Modal>

      <Modal title="手动添加调拨明细" open={manualVisible}
        onCancel={() => setManualVisible(false)}
        onOk={submitManualAdd} okText="添加" confirmLoading={manualLoading}>
        <Form form={manualForm} layout="vertical">
          <Form.Item label="物料" required style={{ marginBottom: 4 }}>
            <Form.Item name="product_id" noStyle rules={[{ required: true, message: '请选择物料' }]}>
              <Select showSearch placeholder="搜索并选择物料（只列出调出仓库当前有库存的数量类物料）" optionFilterProp="label"
                options={manualProducts.map(p => ({
                  value: p.id,
                  label: `${p.name}（${p.sku}）可用 ${manualQtyMap[p.id] ?? 0}${p.unit}`,
                }))}
              />
            </Form.Item>
          </Form.Item>
          <Form.Item noStyle shouldUpdate={(prev, cur) => prev.product_id !== cur.product_id}>
            {({ getFieldValue }) => {
              const selected = manualProducts.find(p => p.id === getFieldValue('product_id'))
              const max = selected ? (manualQtyMap[selected.id] ?? 0) : undefined
              return (
                <Form.Item name="quantity" label="数量" rules={[{ required: true, message: '请输入数量' }]}>
                  <InputNumber min={1} max={max} style={{ width: '100%' }} />
                </Form.Item>
              )
            }}
          </Form.Item>
        </Form>
        <Text type="secondary" style={{ fontSize: 12 }}>
          按序列号追踪的设备请通过扫码添加（需为调出仓库当前在库状态）。
        </Text>
      </Modal>

      <ScannerModal
        open={scannerOpen}
        onClose={() => setScannerOpen(false)}
        onResult={(code) => {
          setScannerOpen(false)
          if (currentOrder) handleScan(code)
        }}
        title="摄像头扫码调拨"
      />
    </div>
  )
}
