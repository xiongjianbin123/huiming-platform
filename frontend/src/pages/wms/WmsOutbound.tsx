import { useState, useEffect } from 'react'
import {
  Card, Table, Button, Tag, Space, Select, Input, AutoComplete, Alert, Empty,
  Modal, message, Typography, Tabs, Pagination, Steps, Form, InputNumber, DatePicker
} from 'antd'
import dayjs from 'dayjs'
import { PlusOutlined, DeleteOutlined, CameraOutlined, SendOutlined, TeamOutlined, ArrowUpOutlined, ArrowDownOutlined, EditOutlined } from '@ant-design/icons'
import { wmsOutboundApi, wmsWarehouseApi, wmsSerialApi, wmsProductApi, wmsInventoryApi } from '../../api/modules'
import { wmsAuthApi } from '../../api/wmsAuth'
import { useScanner } from '../../hooks/useScanner'
import { getCurrentUser, getUser } from '../../api/wmsAuthStorage'
import ScannerModal from '../../components/scanner/ScannerModal'

const { Title, Text } = Typography
const { Option } = Select

interface Product { id: number; barcode?: string; sku: string; name: string; unit: string; enable_serial?: boolean }
interface Warehouse { id: number; name: string }
interface Approver { id: number; displayName: string }
interface OrderItem { id: number; quantity: number; serialNo?: string; createdAt?: string; outboundAt?: string; product: Product; warehouse?: Warehouse }
interface Approval {
  id: number; submissionNo: number; stepOrder: number; stepLabel: string
  requiredApproverName?: string; status: string; actorName?: string
  comment?: string; actedAt?: string
}
interface Order {
  id: number; orderNo: string; customer?: string; operator?: string; status: string
  createdAt: string; items?: OrderItem[]; approvals?: Approval[]
  submittedByUserId?: number; submissionNo?: number; currentApproverName?: string
  reason?: string; remark?: string; itemsCount?: number
}

const STATUS_COLOR: Record<string, string> = {
  draft: 'default', pending_approval: 'processing', confirmed: 'success', rejected: 'error',
}
const STATUS_LABEL: Record<string, string> = {
  draft: '草稿', pending_approval: '待审批', confirmed: '已出库', rejected: '已驳回',
}
const APPROVAL_STEP_STATUS: Record<string, 'wait' | 'process' | 'finish' | 'error'> = {
  pending: 'wait', approved: 'finish', rejected: 'error',
}

export default function WmsOutbound() {
  const [activeTab, setActiveTab] = useState('scan')
  const [warehouses, setWarehouses] = useState<Warehouse[]>([])
  const [warehouseId, setWarehouseId] = useState<number | null>(null)
  const [currentOrder, setCurrentOrder] = useState<Order | null>(null)
  const [customer, setCustomer] = useState('')
  const [customerOptions, setCustomerOptions] = useState<string[]>([])
  const [reason, setReason] = useState('')
  const [remark, setRemark] = useState('')
  const [lastScan, setLastScan] = useState('')
  const [loading, setLoading] = useState(false)
  const [scannerOpen, setScannerOpen] = useState(false)

  // Custom per-order approver selection
  const [approvers, setApprovers] = useState<Approver[]>([])
  const [customApproverIds, setCustomApproverIds] = useState<number[]>([])
  const [approverModalOpen, setApproverModalOpen] = useState(false)

  // Manual (non-scan) item add
  const [manualVisible, setManualVisible] = useState(false)
  const [manualForm] = Form.useForm()
  const [manualLoading, setManualLoading] = useState(false)
  const [manualProducts, setManualProducts] = useState<Product[]>([])
  const [manualQtyMap, setManualQtyMap] = useState<Record<number, number>>({})

  // History tab
  const [history, setHistory] = useState<Order[]>([])
  const [historyTotal, setHistoryTotal] = useState(0)
  const [historyPage, setHistoryPage] = useState(1)
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historyStatus, setHistoryStatus] = useState('')
  const [historySearch, setHistorySearch] = useState('')
  const [detailOrder, setDetailOrder] = useState<Order | null>(null)
  const [detailVisible, setDetailVisible] = useState(false)

  useEffect(() => {
    wmsWarehouseApi.list().then(wRes => {
      const whs = wRes.data
      setWarehouses(whs)
      if (whs.length > 0) setWarehouseId(whs[0].id)
    })
    wmsAuthApi.listApprovers().then(r => setApprovers(r.data))
    wmsOutboundApi.customers().then(r => setCustomerOptions(r.data))
  }, [])

  const moveApprover = (index: number, direction: -1 | 1) => {
    const target = index + direction
    if (target < 0 || target >= customApproverIds.length) return
    const next = [...customApproverIds]
    ;[next[index], next[target]] = [next[target], next[index]]
    setCustomApproverIds(next)
  }

  // USB HID scanner
  useScanner(async (code) => {
    if (activeTab !== 'scan') return
    if (!currentOrder) { message.warning('请先创建出库单'); return }
    await handleScan(code)
  })

  const handleScan = async (code: string) => {
    try {
      const res = await wmsSerialApi.scan(code)
      const result = res.data

      if (result.type === 'product') {
        if (!warehouseId) { message.warning('条形码出库请先选择仓库'); return }
        const item = await wmsOutboundApi.addItem(currentOrder!.id, {
          barcode: code, warehouse_id: warehouseId, quantity: 1
        })
        const newItem = item.data
        setCurrentOrder(prev => prev ? { ...prev, items: [...(prev.items || []), newItem] } : prev)
        setLastScan(`${newItem.product.name}（${code}）`)
        message.success({ content: `已添加: ${newItem.product.name}`, duration: 1.5 })
      } else if (result.type === 'serial') {
        if (result.serial.status === 'out_stock') {
          message.error(`该设备已出库，无法再次出库`)
          return
        }
        const item = await wmsOutboundApi.addItem(currentOrder!.id, { serial_no: code })
        const newItem = item.data
        setCurrentOrder(prev => prev ? { ...prev, items: [...(prev.items || []), newItem] } : prev)
        setLastScan(`${newItem.product.name} [序列号: ${code}]`)
        message.success({ content: `已添加: ${newItem.product.name}`, duration: 1.5 })
      }
    } catch (e: unknown) {
      const err = e as { response?: { status?: number; data?: { detail?: string } } }
      if (err.response?.status === 404) {
        message.error(`序列号未登记，请先入库: ${code}`)
      } else {
        message.error(err.response?.data?.detail || '扫码失败')
      }
    }
  }

  const loadManualProducts = async (whId?: number) => {
    if (!whId) { setManualProducts([]); setManualQtyMap({}); return }
    const [prodRes, invRes] = await Promise.all([
      wmsProductApi.list({ warehouse_id: whId, page_size: 200 }),
      wmsInventoryApi.list({ warehouse_id: whId, page_size: 200 }),
    ])
    const qtyMap: Record<number, number> = {}
    for (const inv of invRes.data.items) qtyMap[inv.product.id] = inv.quantity
    const filtered = (prodRes.data.items as Product[]).filter(p => p.enable_serial || (qtyMap[p.id] ?? 0) > 0)
    setManualProducts(filtered)
    setManualQtyMap(qtyMap)
  }

  const onManualWarehouseChange = (v: number) => {
    manualForm.setFieldsValue({ warehouse_id: v, product_id: undefined, serial_no: undefined })
    loadManualProducts(v)
  }

  const openManualAdd = async () => {
    manualForm.setFieldsValue({ warehouse_id: warehouseId, quantity: 1, outbound_at: dayjs() })
    await loadManualProducts(warehouseId ?? undefined)
    setManualVisible(true)
  }

  const submitManualAdd = async () => {
    const vals = await manualForm.validateFields()
    setManualLoading(true)
    try {
      const product = manualProducts.find(p => p.id === vals.product_id)
      const item = await wmsOutboundApi.addItem(currentOrder!.id, {
        product_id: vals.product_id,
        warehouse_id: vals.warehouse_id,
        quantity: product?.enable_serial ? 1 : vals.quantity,
        serial_no: product?.enable_serial ? vals.serial_no : undefined,
        outbound_at: vals.outbound_at.toISOString(),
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
    if (!reason.trim()) { message.warning('请填写领用事由'); return }
    setLoading(true)
    try {
      const res = await wmsOutboundApi.create({
        customer: customer || undefined, operator: getCurrentUser(), reason: reason.trim(),
      })
      setCurrentOrder({ ...res.data, items: [] })
      setCustomApproverIds([])
    } finally {
      setLoading(false)
    }
  }

  const submitOrder = async () => {
    if (!currentOrder?.items?.length) { message.warning('出库单为空'); return }
    if (!currentOrder?.reason?.trim() && !reason.trim()) { message.warning('领用事由不能为空'); return }
    const chainDesc = customApproverIds.length > 0
      ? `将按顺序经过：${customApproverIds.map(id => approvers.find(a => a.id === id)?.displayName).join(' → ')}`
      : '将按默认审批链顺序审批'
    Modal.confirm({
      title: '提交审批',
      content: `提交后进入审批流程，审批通过后库存才会扣减，提交后不可再修改明细。${chainDesc}。`,
      onOk: async () => {
        setLoading(true)
        try {
          await wmsOutboundApi.submit(currentOrder.id, customApproverIds)
          message.success('已提交审批')
          setCurrentOrder(null)
          setLastScan('')
          setCustomer('')
          setReason('')
          setRemark('')
          setCustomApproverIds([])
        } catch (e: unknown) {
          const err = e as { response?: { data?: { detail?: string } } }
          message.error(err.response?.data?.detail || '提交失败')
        } finally {
          setLoading(false)
        }
      }
    })
  }

  const removeItem = async (itemId: number) => {
    await wmsOutboundApi.removeItem(currentOrder!.id, itemId)
    setCurrentOrder(prev => prev ? { ...prev, items: prev.items?.filter(i => i.id !== itemId) } : prev)
  }

  const customerBlur = async () => {
    if (!currentOrder) return
    try { await wmsOutboundApi.updateCustomer(currentOrder.id, customer) } catch { }
  }

  const reasonBlur = async () => {
    if (!currentOrder) return
    try { await wmsOutboundApi.updateReason(currentOrder.id, reason) } catch { }
  }

  const remarkBlur = async () => {
    if (!currentOrder) return
    try { await wmsOutboundApi.updateRemark(currentOrder.id, remark) } catch { }
  }

  const fetchHistory = async (p = historyPage) => {
    setHistoryLoading(true)
    try {
      const res = await wmsOutboundApi.list({ status: historyStatus || undefined, search: historySearch || undefined, page: p, page_size: 20 })
      setHistory(res.data.items)
      setHistoryTotal(res.data.total)
    } finally {
      setHistoryLoading(false)
    }
  }

  const onTabChange = (key: string) => {
    setActiveTab(key)
    if (key === 'history' && history.length === 0) fetchHistory()
  }

  const viewDetail = async (row: Order) => {
    setDetailVisible(true)
    const res = await wmsOutboundApi.get(row.id)
    setDetailOrder(res.data)
  }

  const resumeDraft = async (row: Order) => {
    const res = await wmsOutboundApi.get(row.id)
    const order = res.data
    setCurrentOrder(order)
    setCustomer(order.customer || '')
    setReason(order.reason || '')
    setRemark(order.remark || '')
    setCustomApproverIds([])
    setLastScan('')
    setDetailVisible(false)
    setActiveTab('scan')
  }

  const resetToDraft = async (order: Order) => {
    try {
      await wmsOutboundApi.resetToDraft(order.id)
      message.success('已退回草稿，可重新编辑后再次提交')
      setDetailVisible(false)
      fetchHistory()
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } }
      message.error(err.response?.data?.detail || '操作失败')
    }
  }

  const adminOverride = (order: Order) => {
    let reason = ''
    Modal.confirm({
      title: '管理员应急放行',
      content: (
        <div>
          <Text type="danger">将跳过审批流程直接扣减库存，请填写理由（将被记录）：</Text>
          <Input.TextArea rows={2} style={{ marginTop: 8 }} onChange={e => { reason = e.target.value }} />
        </div>
      ),
      onOk: async () => {
        if (!reason.trim()) { message.error('请填写理由'); return Promise.reject() }
        try {
          await wmsOutboundApi.confirmOverride(order.id, reason.trim())
          message.success('已应急放行')
          setDetailVisible(false)
          fetchHistory()
        } catch (e: unknown) {
          const err = e as { response?: { data?: { detail?: string } } }
          message.error(err.response?.data?.detail || '操作失败')
        }
      },
    })
  }

  const scanColumns = [
    { title: '#', key: 'index', width: 50, align: 'center' as const, render: (_: unknown, __: unknown, i: number) => i + 1 },
    {
      title: '条形码 / 序列号', width: 200,
      render: (_: unknown, r: OrderItem) => r.serialNo
        ? <><Tag color="orange" style={{ fontSize: 11 }}>序列号</Tag> {r.serialNo}</>
        : r.product.barcode || '—',
    },
    { title: '物料名称', dataIndex: ['product', 'name'], ellipsis: true },
    { title: '出库仓库', width: 100, render: (_: unknown, r: OrderItem) => r.warehouse?.name || '—' },
    { title: '数量', width: 80, align: 'center' as const, render: (_: unknown, r: OrderItem) => `${r.quantity} ${r.product.unit}` },
    {
      title: '填单时间', width: 140, align: 'center' as const,
      render: (_: unknown, r: OrderItem) => r.createdAt ? new Date(r.createdAt).toLocaleString('zh-CN') : '—',
    },
    {
      title: '出库时间', width: 140, align: 'center' as const,
      render: (_: unknown, r: OrderItem) => r.outboundAt ? new Date(r.outboundAt).toLocaleString('zh-CN') : '—',
    },
    {
      title: '操作', width: 70, align: 'center' as const,
      render: (_: unknown, r: OrderItem) => (
        <Button size="small" type="link" danger icon={<DeleteOutlined />} onClick={() => removeItem(r.id)} />
      ),
    },
  ]

  const historyColumns = [
    { title: '出库单号', dataIndex: 'orderNo', width: 160 },
    { title: '状态', dataIndex: 'status', width: 90, align: 'center' as const, render: (v: string) => <Tag color={STATUS_COLOR[v]}>{STATUS_LABEL[v]}</Tag> },
    { title: '客户', dataIndex: 'customer', render: (v: string) => v || '—' },
    { title: '领用事由', dataIndex: 'reason', ellipsis: true, render: (v: string) => v || '—' },
    { title: '备注', dataIndex: 'remark', ellipsis: true, render: (v: string) => v || '—' },
    { title: '明细数', dataIndex: 'itemsCount', width: 80, align: 'center' as const },
    { title: '操作人', dataIndex: 'operator', width: 90 },
    { title: '创建时间', dataIndex: 'createdAt', width: 160, render: (v: string) => new Date(v).toLocaleString('zh-CN') },
    {
      title: '操作', width: 140, render: (_: unknown, r: Order) => (
        <Space size={4}>
          <Button size="small" type="link" onClick={() => viewDetail(r)}>详情</Button>
          {r.status === 'draft' && (
            <Button size="small" type="link" onClick={() => resumeDraft(r)}>继续编辑</Button>
          )}
        </Space>
      ),
    },
  ]

  return (
    <div style={{ padding: 24 }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={5} style={{ margin: 0 }}>扫码出库</Title>
        <div style={{ color: '#999', fontSize: 12 }}>WMS系统 / 扫码出库</div>
      </div>

      <Card size="small">
        <Tabs activeKey={activeTab} onChange={onTabChange} items={[
          { key: 'scan', label: '扫码出库' },
          { key: 'history', label: '出库历史' },
        ]} />

        {activeTab === 'scan' && (
          <>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
              <Select value={warehouseId} onChange={setWarehouseId} placeholder="选择仓库（条形码出库用）" style={{ width: 190 }}>
                {warehouses.map(w => <Option key={w.id} value={w.id}>{w.name}</Option>)}
              </Select>
              <Input placeholder="领用事由（必填）" style={{ width: 220 }} value={reason}
                status={!reason.trim() ? 'error' : undefined}
                onChange={e => setReason(e.target.value)} onBlur={reasonBlur} allowClear />
              {!currentOrder ? (
                <Button type="primary" icon={<PlusOutlined />} loading={loading} onClick={createOrder}>
                  新建出库单
                </Button>
              ) : (
                <>
                  <Tag color="blue" style={{ fontSize: 14, padding: '4px 12px' }}>{currentOrder.orderNo}</Tag>
                  <AutoComplete
                    placeholder="客户（可选，可输入新的或选择历史）" style={{ width: 200 }} value={customer}
                    options={customerOptions.map(c => ({ value: c }))}
                    filterOption={(input, option) => !!option?.value.toLowerCase().includes(input.toLowerCase())}
                    onChange={setCustomer} onBlur={customerBlur} allowClear
                  />
                  <Input placeholder="备注（可选）" style={{ width: 180 }} value={remark}
                    onChange={e => setRemark(e.target.value)} onBlur={remarkBlur} allowClear
                  />
                  <Button icon={<CameraOutlined />} onClick={() => setScannerOpen(true)}>
                    摄像头扫码
                  </Button>
                  <Button icon={<EditOutlined />} onClick={openManualAdd}>
                    手动添加
                  </Button>
                  <Button icon={<TeamOutlined />} onClick={() => setApproverModalOpen(true)}>
                    指定审批人{customApproverIds.length > 0 ? `（${customApproverIds.length}）` : ''}
                  </Button>
                  <Button type="primary" style={{ background: '#ff7a00' }} loading={loading}
                    icon={<SendOutlined />} onClick={submitOrder}>
                    提交审批（{currentOrder.items?.length || 0} 条）
                  </Button>
                </>
              )}
            </div>

            {currentOrder && customApproverIds.length > 0 && (
              <Alert
                type="info" showIcon closable={false} style={{ marginBottom: 12 }}
                message={`本单将按自定义顺序审批：${customApproverIds.map(id => approvers.find(a => a.id === id)?.displayName).join(' → ')}`}
              />
            )}

            {currentOrder && lastScan && (
              <Alert message={`最近扫描: ${lastScan}`} type="success" showIcon closable={false} style={{ marginBottom: 12 }} />
            )}

            {!currentOrder ? (
              <Empty description="点击「新建出库单」开始扫描出库" style={{ marginTop: 40 }}>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  支持USB扫码枪（直接扫描）或手机摄像头扫码
                </Text>
              </Empty>
            ) : (
              <Table dataSource={currentOrder.items || []} columns={scanColumns}
                rowKey="id" size="small" pagination={false} />
            )}
          </>
        )}

        {activeTab === 'history' && (
          <>
            <div style={{ display: 'flex', gap: 12, marginBottom: 12 }}>
              <Input.Search placeholder="出库单号/客户" style={{ width: 200 }} allowClear
                onSearch={v => { setHistorySearch(v); setHistoryPage(1); fetchHistory(1) }}
                onChange={e => !e.target.value && (setHistorySearch(''), setHistoryPage(1), fetchHistory(1))} />
              <Select value={historyStatus || undefined} onChange={v => { setHistoryStatus(v || ''); setHistoryPage(1); fetchHistory(1) }}
                placeholder="全部状态" style={{ width: 130 }} allowClear>
                <Option value="draft">草稿</Option>
                <Option value="pending_approval">待审批</Option>
                <Option value="confirmed">已出库</Option>
                <Option value="rejected">已驳回</Option>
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

      {/* Order detail modal */}
      <Modal title="出库单详情" open={detailVisible} onCancel={() => setDetailVisible(false)}
        footer={null} width={760}>
        {detailOrder && (
          <>
            <Space style={{ marginBottom: 12 }} wrap>
              <Text>单号：<Text strong>{detailOrder.orderNo}</Text></Text>
              <Tag color={STATUS_COLOR[detailOrder.status]}>{STATUS_LABEL[detailOrder.status]}</Tag>
              <Text>客户：{detailOrder.customer || '—'}</Text>
              <Text>事由：{detailOrder.reason || '—'}</Text>
              <Text>备注：{detailOrder.remark || '—'}</Text>
              <Text>操作人：{detailOrder.operator || '—'}</Text>
              {detailOrder.status === 'pending_approval' && detailOrder.currentApproverName && (
                <Text type="warning">等待「{detailOrder.currentApproverName}」审批</Text>
              )}
            </Space>

            {detailOrder.approvals && detailOrder.approvals.length > 0 && (
              <Steps
                size="small"
                style={{ marginBottom: 16 }}
                items={detailOrder.approvals
                  .filter(a => a.submissionNo === detailOrder.submissionNo)
                  .map(a => ({
                    title: a.stepLabel,
                    description: a.actorName
                      ? `${a.status === 'rejected' ? '驳回' : '通过'}：${a.actorName}${a.comment ? `（${a.comment}）` : ''}`
                      : a.requiredApproverName,
                    status: APPROVAL_STEP_STATUS[a.status] || 'wait',
                  }))}
              />
            )}

            <Table
              dataSource={detailOrder.items || []}
              columns={[
                { title: '条形码/序列号', width: 200, render: (_: unknown, r: OrderItem) => r.serialNo ? <><Tag color="orange" style={{ fontSize: 11 }}>序列号</Tag> {r.serialNo}</> : r.product.barcode || '—' },
                { title: '物料名称', dataIndex: ['product', 'name'] },
                { title: '仓库', width: 100, render: (_: unknown, r: OrderItem) => r.warehouse?.name || '—' },
                { title: '数量', width: 80, align: 'center' as const, render: (_: unknown, r: OrderItem) => `${r.quantity} ${r.product.unit}` },
                {
                  title: '填单时间', width: 140, align: 'center' as const,
                  render: (_: unknown, r: OrderItem) => r.createdAt ? new Date(r.createdAt).toLocaleString('zh-CN') : '—',
                },
                {
                  title: '出库时间', width: 140, align: 'center' as const,
                  render: (_: unknown, r: OrderItem) => r.outboundAt ? new Date(r.outboundAt).toLocaleString('zh-CN') : '—',
                },
              ]}
              rowKey="id" size="small" pagination={false}
            />

            <div style={{ marginTop: 16, textAlign: 'right' }}>
              <Space>
                {detailOrder.status === 'draft' && (
                  <Button type="primary" onClick={() => resumeDraft(detailOrder)}>继续编辑</Button>
                )}
                {detailOrder.status === 'rejected' &&
                  (getUser()?.isAdmin || getUser()?.id === detailOrder.submittedByUserId) && (
                    <Button onClick={() => resetToDraft(detailOrder)}>退回草稿重新提交</Button>
                  )}
                {getUser()?.isAdmin && (detailOrder.status === 'draft' || detailOrder.status === 'pending_approval') && (
                  <Button danger onClick={() => adminOverride(detailOrder)}>管理员应急放行</Button>
                )}
              </Space>
            </div>
          </>
        )}
      </Modal>

      {/* Manual (non-scan) item add */}
      <Modal title="手动添加出库明细" open={manualVisible}
        onCancel={() => setManualVisible(false)}
        onOk={submitManualAdd} okText="添加" confirmLoading={manualLoading}>
        <Form form={manualForm} layout="vertical">
          <Form.Item name="warehouse_id" label="出库仓库" rules={[{ required: true, message: '请选择仓库' }]}>
            <Select placeholder="选择仓库" onChange={onManualWarehouseChange}>
              {warehouses.map(w => <Option key={w.id} value={w.id}>{w.name}</Option>)}
            </Select>
          </Form.Item>
          <Form.Item label="物料" required style={{ marginBottom: 4 }}>
            <Form.Item name="product_id" noStyle rules={[{ required: true, message: '请选择物料' }]}>
              <Select showSearch placeholder="搜索并选择物料（只列出该仓库当前有库存的）" optionFilterProp="label"
                options={manualProducts.map(p => ({
                  value: p.id,
                  label: p.enable_serial
                    ? `${p.name}（${p.sku}）[序列号追踪]`
                    : `${p.name}（${p.sku}）可用 ${manualQtyMap[p.id] ?? 0}${p.unit}`,
                }))}
              />
            </Form.Item>
          </Form.Item>
          <Form.Item noStyle shouldUpdate={(prev, cur) => prev.product_id !== cur.product_id}>
            {({ getFieldValue }) => {
              const selected = manualProducts.find(p => p.id === getFieldValue('product_id'))
              if (selected?.enable_serial) {
                return (
                  <Form.Item name="serial_no" label="资产编号 / 序列号" rules={[{ required: true, message: '请输入资产编号' }]}>
                    <Input placeholder="填写该仓库在库的资产编号" />
                  </Form.Item>
                )
              }
              const max = selected ? (manualQtyMap[selected.id] ?? 0) : undefined
              return (
                <Form.Item name="quantity" label="数量" rules={[{ required: true, message: '请输入数量' }]}>
                  <InputNumber min={1} max={max} style={{ width: '100%' }} />
                </Form.Item>
              )
            }}
          </Form.Item>
          <Form.Item name="outbound_at" label="出库时间" rules={[{ required: true, message: '请选择出库时间' }]}>
            <DatePicker showTime style={{ width: '100%' }} />
          </Form.Item>
        </Form>
        <Text type="secondary" style={{ fontSize: 12 }}>
          物料下拉只列出所选仓库当前有库存的物料（按序列号追踪的设备除外，需填写具体资产编号）。
        </Text>
      </Modal>

      {/* 摄像头扫码（条码+OCR文字识别） */}
      <ScannerModal
        open={scannerOpen}
        onClose={() => setScannerOpen(false)}
        onResult={(code) => {
          setScannerOpen(false)
          if (currentOrder) handleScan(code)
        }}
        title="摄像头扫码出库"
      />

      <Modal
        title="指定本单的审批人（可选）"
        open={approverModalOpen}
        onCancel={() => setApproverModalOpen(false)}
        footer={
          <Space>
            <Button onClick={() => setCustomApproverIds([])}>清除，使用默认审批链</Button>
            <Button type="primary" onClick={() => setApproverModalOpen(false)}>完成</Button>
          </Space>
        }
      >
        <Text type="secondary" style={{ fontSize: 12 }}>
          不选则按管理员配置的默认审批链走；选择后按下方顺序逐级审批。
        </Text>
        <Select
          mode="multiple"
          placeholder="选择审批人（按选择顺序即为审批顺序）"
          style={{ width: '100%', margin: '12px 0' }}
          value={customApproverIds}
          onChange={setCustomApproverIds}
          optionFilterProp="label"
          options={approvers.map(a => ({ value: a.id, label: a.displayName }))}
        />
        {customApproverIds.length > 0 && (
          <Space direction="vertical" style={{ width: '100%' }}>
            {customApproverIds.map((id, idx) => (
              <Space key={id} style={{ width: '100%', justifyContent: 'space-between' }}>
                <span>{idx + 1}. {approvers.find(a => a.id === id)?.displayName}</span>
                <Space size={4}>
                  <Button size="small" icon={<ArrowUpOutlined />} disabled={idx === 0} onClick={() => moveApprover(idx, -1)} />
                  <Button size="small" icon={<ArrowDownOutlined />} disabled={idx === customApproverIds.length - 1} onClick={() => moveApprover(idx, 1)} />
                </Space>
              </Space>
            ))}
          </Space>
        )}
      </Modal>
    </div>
  )
}
