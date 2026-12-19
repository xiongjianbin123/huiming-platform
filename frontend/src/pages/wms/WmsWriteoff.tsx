import { useState, useEffect } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  Card, Table, Button, Tag, Space, Select, Input, Empty,
  Modal, message, Typography, Tabs, Pagination, Form, InputNumber
} from 'antd'
import { PlusOutlined, DeleteOutlined, CameraOutlined, SendOutlined, EditOutlined } from '@ant-design/icons'
import { wmsWriteoffApi, wmsWarehouseApi, wmsSerialApi, wmsProductApi } from '../../api/modules'
import { useScanner } from '../../hooks/useScanner'
import { getUser } from '../../api/wmsAuthStorage'
import ScannerModal from '../../components/scanner/ScannerModal'

const { Title, Text } = Typography
const { Option } = Select

interface Product { id: number; barcode?: string; sku: string; name: string; unit: string; enable_serial?: boolean }
interface Warehouse { id: number; name: string }
interface WriteoffItem { id: number; quantity: number; serialNo?: string; reason?: string; product: Product }
interface WriteoffOrder {
  id: number; orderNo: string; status: string; writeoffType: string
  warehouse?: Warehouse; operator?: string; createdByUserId?: number
  createdAt: string; totalValue: number; approvalTier: string; rejectComment?: string
  items?: WriteoffItem[]; itemsCount?: number
}

const STATUS_COLOR: Record<string, string> = {
  draft: 'default', submitted: 'processing', confirmed: 'success', rejected: 'error', cancelled: 'error',
}
const STATUS_LABEL: Record<string, string> = {
  draft: '草稿', submitted: '待确认', confirmed: '已核销', rejected: '已驳回', cancelled: '已作废',
}
const TYPE_LABEL: Record<string, string> = { scrap: '报废', loss: '损耗' }
const TYPE_COLOR: Record<string, string> = { scrap: 'red', loss: 'orange' }

export default function WmsWriteoff() {
  const [searchParams] = useSearchParams()
  const [activeTab, setActiveTab] = useState('work')
  const [warehouses, setWarehouses] = useState<Warehouse[]>([])
  const [warehouseId, setWarehouseId] = useState<number | null>(null)
  const [writeoffType, setWriteoffType] = useState('scrap')
  const [currentOrder, setCurrentOrder] = useState<WriteoffOrder | null>(null)
  const [loading, setLoading] = useState(false)
  const [scannerOpen, setScannerOpen] = useState(false)
  const [scanInput, setScanInput] = useState('')
  const [scanReason, setScanReason] = useState('')

  const [manualVisible, setManualVisible] = useState(false)
  const [manualForm] = Form.useForm()
  const [manualLoading, setManualLoading] = useState(false)
  const [allProducts, setAllProducts] = useState<Product[]>([])

  const [history, setHistory] = useState<WriteoffOrder[]>([])
  const [historyTotal, setHistoryTotal] = useState(0)
  const [historyPage, setHistoryPage] = useState(1)
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historyStatus, setHistoryStatus] = useState('')
  const [detailOrder, setDetailOrder] = useState<WriteoffOrder | null>(null)
  const [detailVisible, setDetailVisible] = useState(false)

  const prefillProductId = searchParams.get('productId') ? Number(searchParams.get('productId')) : undefined
  const prefillWarehouseId = searchParams.get('warehouseId') ? Number(searchParams.get('warehouseId')) : undefined

  useEffect(() => {
    wmsWarehouseApi.list().then(wRes => {
      const whs = wRes.data
      setWarehouses(whs)
      if (prefillWarehouseId) setWarehouseId(prefillWarehouseId)
      else if (whs.length > 0) setWarehouseId(whs[0].id)
    })
    wmsProductApi.list({ page_size: 200 }).then(r => setAllProducts(r.data.items))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useScanner(async (code) => {
    if (activeTab !== 'work') return
    if (!currentOrder || currentOrder.status !== 'draft') return
    await handleScan(code)
  })

  const handleScan = async (code: string) => {
    if (!currentOrder) return
    if (!scanReason.trim()) { message.warning('请先填写本次原因'); return }
    try {
      const res = await wmsSerialApi.scan(code)
      const result = res.data
      let item
      if (result.type === 'product') {
        item = await wmsWriteoffApi.addItem(currentOrder.id, { barcode: code, quantity: 1, reason: scanReason.trim() })
      } else {
        item = await wmsWriteoffApi.addItem(currentOrder.id, { serial_no: code, reason: scanReason.trim() })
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

  const openManualAdd = () => {
    manualForm.setFieldsValue({ quantity: 1, product_id: prefillProductId })
    setManualVisible(true)
  }

  const submitManualAdd = async () => {
    const vals = await manualForm.validateFields()
    setManualLoading(true)
    try {
      const item = await wmsWriteoffApi.addItem(currentOrder!.id, {
        product_id: vals.product_id, quantity: vals.quantity, reason: vals.reason,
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
    if (!warehouseId) { message.warning('请先选择仓库'); return }
    setLoading(true)
    try {
      const res = await wmsWriteoffApi.create(warehouseId, writeoffType)
      setCurrentOrder({ ...res.data, items: [] })
      if (prefillProductId) setTimeout(openManualAdd, 200)
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } }
      message.error(err.response?.data?.detail || '创建失败')
    } finally {
      setLoading(false)
    }
  }

  const removeItem = async (itemId: number) => {
    await wmsWriteoffApi.removeItem(currentOrder!.id, itemId)
    setCurrentOrder(prev => prev ? { ...prev, items: prev.items?.filter(i => i.id !== itemId) } : prev)
  }

  const submitOrder = () => {
    if (!currentOrder?.items?.length) { message.warning('核销单为空'); return }
    Modal.confirm({
      title: '提交核销单',
      content: '提交后需管理员确认才会正式扣减库存，提交后不可再修改明细。',
      onOk: async () => {
        setLoading(true)
        try {
          await wmsWriteoffApi.submit(currentOrder.id)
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

  const cancelOrder = (target: WriteoffOrder, fromDetail = false) => {
    Modal.confirm({
      title: '作废核销单',
      content: '作废后不产生任何库存变化。',
      onOk: async () => {
        try {
          await wmsWriteoffApi.cancel(target.id)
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

  const confirmOrder = (target: WriteoffOrder) => {
    Modal.confirm({
      title: '确认核销',
      content: '确认后将正式扣减库存，此操作不可撤销。',
      onOk: async () => {
        try {
          await wmsWriteoffApi.confirm(target.id)
          message.success('已确认核销')
          setDetailVisible(false)
          fetchHistory()
        } catch (e: unknown) {
          const err = e as { response?: { data?: { detail?: string } } }
          message.error(err.response?.data?.detail || '操作失败')
        }
      },
    })
  }

  const rejectOrder = (target: WriteoffOrder) => {
    let comment = ''
    Modal.confirm({
      title: '驳回核销单',
      content: (
        <div>
          <Text type="danger">请填写驳回理由（将被记录）：</Text>
          <Input.TextArea rows={2} style={{ marginTop: 8 }} onChange={e => { comment = e.target.value }} />
        </div>
      ),
      onOk: async () => {
        if (!comment.trim()) { message.error('请填写驳回理由'); return Promise.reject() }
        try {
          await wmsWriteoffApi.reject(target.id, comment.trim())
          message.success('已驳回')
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
      const res = await wmsWriteoffApi.list({ status: historyStatus || undefined, page: p, page_size: 20 })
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

  const viewDetail = async (row: WriteoffOrder) => {
    setDetailVisible(true)
    const res = await wmsWriteoffApi.get(row.id)
    setDetailOrder(res.data)
  }

  const itemColumns = [
    { title: '#', key: 'index', width: 50, align: 'center' as const, render: (_: unknown, __: unknown, i: number) => i + 1 },
    {
      title: '条形码/序列号', width: 160,
      render: (_: unknown, r: WriteoffItem) => r.serialNo
        ? <><Tag color="orange" style={{ fontSize: 11 }}>序列号</Tag> {r.serialNo}</>
        : r.product.barcode || '—',
    },
    { title: '物料名称', dataIndex: ['product', 'name'], ellipsis: true },
    { title: '数量', width: 80, align: 'center' as const, render: (_: unknown, r: WriteoffItem) => `${r.quantity} ${r.product.unit}` },
    { title: '原因', dataIndex: 'reason', ellipsis: true },
    {
      title: '操作', width: 70, align: 'center' as const,
      render: (_: unknown, r: WriteoffItem) => (
        <Button size="small" type="link" danger icon={<DeleteOutlined />} onClick={() => removeItem(r.id)} />
      ),
    },
  ]

  const historyColumns = [
    { title: '核销单号', dataIndex: 'orderNo', width: 150 },
    { title: '类型', dataIndex: 'writeoffType', width: 80, align: 'center' as const, render: (v: string) => <Tag color={TYPE_COLOR[v]}>{TYPE_LABEL[v]}</Tag> },
    { title: '仓库', render: (_: unknown, r: WriteoffOrder) => r.warehouse?.name || '—', width: 110 },
    { title: '状态', dataIndex: 'status', width: 90, align: 'center' as const, render: (v: string) => <Tag color={STATUS_COLOR[v]}>{STATUS_LABEL[v]}</Tag> },
    { title: '明细数', dataIndex: 'itemsCount', width: 70, align: 'center' as const },
    {
      title: '金额', dataIndex: 'totalValue', width: 100, align: 'right' as const,
      render: (v: number) => v > 0 ? `¥${v.toLocaleString('zh-CN', { maximumFractionDigits: 0 })}` : '—',
    },
    { title: '审批档位提示', dataIndex: 'approvalTier', ellipsis: true },
    { title: '操作人', dataIndex: 'operator', width: 90 },
    { title: '操作', width: 80, render: (_: unknown, r: WriteoffOrder) => <Button size="small" type="link" onClick={() => viewDetail(r)}>详情</Button> },
  ]

  return (
    <div style={{ padding: 24 }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={5} style={{ margin: 0 }}>报废/损耗核销</Title>
        <div style={{ color: '#999', fontSize: 12 }}>WMS系统 / 报废/损耗核销</div>
      </div>

      <Card size="small">
        <Tabs activeKey={activeTab} onChange={onTabChange} items={[
          { key: 'work', label: '核销作业' },
          { key: 'history', label: '核销历史' },
        ]} />

        {activeTab === 'work' && (
          <>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
              {!currentOrder ? (
                <>
                  <Select value={warehouseId} onChange={setWarehouseId} placeholder="选择仓库" style={{ width: 180 }}>
                    {warehouses.map(w => <Option key={w.id} value={w.id}>{w.name}</Option>)}
                  </Select>
                  <Select value={writeoffType} onChange={setWriteoffType} style={{ width: 120 }}>
                    <Option value="scrap">报废</Option>
                    <Option value="loss">损耗</Option>
                  </Select>
                  <Button type="primary" icon={<PlusOutlined />} loading={loading} onClick={createOrder}>
                    新建核销单
                  </Button>
                </>
              ) : (
                <>
                  <Tag color="blue" style={{ fontSize: 14, padding: '4px 12px' }}>{currentOrder.orderNo}</Tag>
                  <Tag color={TYPE_COLOR[currentOrder.writeoffType]}>{TYPE_LABEL[currentOrder.writeoffType]}</Tag>
                  <Text>仓库：{currentOrder.warehouse?.name}</Text>
                  <Input placeholder="本次原因（必填，用于接下来扫码添加的明细）" style={{ width: 260 }}
                    value={scanReason} onChange={e => setScanReason(e.target.value)} allowClear />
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
                    提交核销（{currentOrder.items?.length || 0} 条）
                  </Button>
                  <Button danger onClick={() => cancelOrder(currentOrder)}>作废</Button>
                </>
              )}
            </div>

            {!currentOrder ? (
              <Empty description="选择仓库和类型并新建核销单" style={{ marginTop: 40 }} />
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
                <Option value="confirmed">已核销</Option>
                <Option value="rejected">已驳回</Option>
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

      <Modal title="核销单详情" open={detailVisible} onCancel={() => setDetailVisible(false)}
        footer={null} width={780}>
        {detailOrder && (
          <>
            <Space style={{ marginBottom: 12 }} wrap>
              <Text>单号：<Text strong>{detailOrder.orderNo}</Text></Text>
              <Tag color={TYPE_COLOR[detailOrder.writeoffType]}>{TYPE_LABEL[detailOrder.writeoffType]}</Tag>
              <Tag color={STATUS_COLOR[detailOrder.status]}>{STATUS_LABEL[detailOrder.status]}</Tag>
              <Text>仓库：{detailOrder.warehouse?.name || '—'}</Text>
              <Text>操作人：{detailOrder.operator || '—'}</Text>
              <Text>金额：{detailOrder.totalValue > 0 ? `¥${detailOrder.totalValue.toLocaleString('zh-CN')}` : '—'}</Text>
              <Text type="secondary">{detailOrder.approvalTier}</Text>
            </Space>

            {detailOrder.status === 'rejected' && detailOrder.rejectComment && (
              <div style={{ background: '#fff1f0', border: '1px solid #ffccc7', borderRadius: 6, padding: '8px 12px', marginBottom: 16, fontSize: 12, color: '#a8071a' }}>
                驳回理由：{detailOrder.rejectComment}
              </div>
            )}

            <Table
              dataSource={detailOrder.items || []}
              columns={[
                { title: '条形码/序列号', width: 160, render: (_: unknown, r: WriteoffItem) => r.serialNo ? <><Tag color="orange" style={{ fontSize: 11 }}>序列号</Tag> {r.serialNo}</> : r.product.barcode || '—' },
                { title: '物料名称', dataIndex: ['product', 'name'] },
                { title: '数量', width: 80, align: 'center' as const, render: (_: unknown, r: WriteoffItem) => `${r.quantity} ${r.product.unit}` },
                { title: '原因', dataIndex: 'reason' },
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
                  <>
                    <Button onClick={() => rejectOrder(detailOrder)}>驳回</Button>
                    <Button type="primary" onClick={() => confirmOrder(detailOrder)}>确认核销</Button>
                  </>
                )}
              </Space>
            </div>
          </>
        )}
      </Modal>

      <Modal title="手动添加核销明细" open={manualVisible}
        onCancel={() => setManualVisible(false)}
        onOk={submitManualAdd} okText="添加" confirmLoading={manualLoading}>
        <Form form={manualForm} layout="vertical">
          <Form.Item label="物料" required style={{ marginBottom: 4 }}>
            <Form.Item name="product_id" noStyle rules={[{ required: true, message: '请选择物料' }]}>
              <Select showSearch placeholder="搜索并选择物料" optionFilterProp="label"
                options={allProducts.filter(p => !p.enable_serial).map(p => ({ value: p.id, label: `${p.name}（${p.sku}）` }))}
              />
            </Form.Item>
          </Form.Item>
          <Form.Item name="quantity" label="数量" rules={[{ required: true, message: '请输入数量' }]}>
            <InputNumber min={1} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="reason" label="原因" rules={[{ required: true, message: '请填写原因' }]}>
            <Input.TextArea rows={2} placeholder="请说明报废/损耗原因" />
          </Form.Item>
        </Form>
        <Text type="secondary" style={{ fontSize: 12 }}>
          按序列号追踪的设备请通过扫码添加（需先在上方填写本次原因）。
        </Text>
      </Modal>

      <ScannerModal
        open={scannerOpen}
        onClose={() => setScannerOpen(false)}
        onResult={(code) => {
          setScannerOpen(false)
          if (currentOrder) handleScan(code)
        }}
        title="摄像头扫码核销"
      />
    </div>
  )
}
