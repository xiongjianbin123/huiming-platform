import { useState, useEffect } from 'react'
import {
  Card, Table, Button, Tag, Space, Select, Input, AutoComplete, Alert, Empty,
  Modal, message, Typography, Tabs, Pagination, InputNumber, DatePicker, Form, Checkbox
} from 'antd'
import { PlusOutlined, CheckOutlined, DeleteOutlined, CameraOutlined, EditOutlined } from '@ant-design/icons'
import { wmsInboundApi, wmsWarehouseApi, wmsSerialApi, wmsProductApi } from '../../api/modules'
import { useScanner } from '../../hooks/useScanner'
import { getCurrentUser } from '../../api/wmsAuthStorage'
import ScannerModal from '../../components/scanner/ScannerModal'
import dayjs from 'dayjs'

const { Title, Text } = Typography
const { Option } = Select

interface Product { id: number; barcode?: string; sku: string; name: string; unit: string; enable_serial?: boolean }
interface Warehouse { id: number; name: string }
interface OrderItem { id: number; quantity: number; serialNo?: string; inboundAt?: string; product: Product; warehouse: Warehouse }
interface Order { id: number; orderNo: string; supplier?: string; operator?: string; remark?: string; status: string; createdAt: string; items?: OrderItem[]; itemsCount?: number }

const STATUS_COLOR: Record<string, string> = { draft: 'warning', confirmed: 'success' }
const STATUS_LABEL: Record<string, string> = { draft: '草稿', confirmed: '已确认' }

export default function WmsInbound() {
  const [activeTab, setActiveTab] = useState('scan')
  const [warehouses, setWarehouses] = useState<Warehouse[]>([])
  const [warehouseId, setWarehouseId] = useState<number | null>(null)
  const [currentOrder, setCurrentOrder] = useState<Order | null>(null)
  const [supplier, setSupplier] = useState('')
  const [supplierOptions, setSupplierOptions] = useState<string[]>([])
  const [remark, setRemark] = useState('')
  const [lastScan, setLastScan] = useState('')
  const [loading, setLoading] = useState(false)
  const [scannerOpen, setScannerOpen] = useState(false)

  // First-time serial registration dialog
  const [registerVisible, setRegisterVisible] = useState(false)
  const [pendingSerial, setPendingSerial] = useState('')
  const [registerProductId, setRegisterProductId] = useState<number | null>(null)
  const [allProducts, setAllProducts] = useState<Product[]>([])
  const [registerLoading, setRegisterLoading] = useState(false)

  // Manual (non-scan) item add
  const [manualVisible, setManualVisible] = useState(false)
  const [manualForm] = Form.useForm()
  const [manualLoading, setManualLoading] = useState(false)
  const [manualProducts, setManualProducts] = useState<Product[]>([])
  const [manualShowAll, setManualShowAll] = useState(false)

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
    Promise.all([wmsWarehouseApi.list(), wmsInboundApi.suppliers()]).then(([wRes, sRes]) => {
      const whs = wRes.data
      setWarehouses(whs)
      if (whs.length > 0) setWarehouseId(whs[0].id)
      setSupplierOptions(sRes.data)
    })
  }, [])

  // USB HID barcode scanner
  useScanner(async (code) => {
    if (activeTab !== 'scan') return
    if (!currentOrder) { message.warning('请先创建入库单'); return }
    if (!warehouseId) { message.warning('请先选择仓库'); return }
    await handleScan(code)
  })

  const handleScan = async (code: string) => {
    try {
      const res = await wmsSerialApi.scan(code)
      const result = res.data

      if (result.type === 'product') {
        const item = await wmsInboundApi.addItem(currentOrder!.id, {
          barcode: code, warehouse_id: warehouseId, quantity: 1
        })
        const newItem = item.data
        setCurrentOrder(prev => prev ? { ...prev, items: [...(prev.items || []), newItem] } : prev)
        setLastScan(`${newItem.product.name}（${code}）`)
        message.success({ content: `已添加: ${newItem.product.name}`, duration: 1.5 })
      } else if (result.type === 'serial') {
        if (result.serial.status === 'in_stock') {
          Modal.confirm({
            title: '重复入库确认',
            content: `序列号 ${code} 当前在库（${result.serial.warehouse?.name ?? '未知仓库'}），确认要重新入库？`,
            onOk: () => addSerialItem(code, null),
          })
          return
        }
        await addSerialItem(code, null)
      }
    } catch (e: unknown) {
      const err = e as { response?: { status?: number; data?: { detail?: string } } }
      if (err.response?.status === 404) {
        setPendingSerial(code)
        setRegisterProductId(null)
        if (allProducts.length === 0) {
          const pRes = await wmsProductApi.list({ page_size: 200 })
          setAllProducts(pRes.data.items)
        }
        setRegisterVisible(true)
      } else {
        message.error(err.response?.data?.detail || '扫码失败')
      }
    }
  }

  const addSerialItem = async (serialNo: string, productId: number | null) => {
    const item = await wmsInboundApi.addItem(currentOrder!.id, {
      serial_no: serialNo, warehouse_id: warehouseId, product_id: productId || undefined
    })
    const newItem = item.data
    setCurrentOrder(prev => prev ? { ...prev, items: [...(prev.items || []), newItem] } : prev)
    setLastScan(`${newItem.product.name} [序列号]`)
    message.success({ content: `已添加: ${newItem.product.name}`, duration: 1.5 })
  }

  const confirmRegister = async () => {
    if (!registerProductId) { message.warning('请选择产品型号'); return }
    setRegisterLoading(true)
    try {
      await addSerialItem(pendingSerial, registerProductId)
      setRegisterVisible(false)
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } }
      message.error(err.response?.data?.detail || '登记失败')
    } finally {
      setRegisterLoading(false)
    }
  }

  const loadManualProducts = async (whId?: number, showAll?: boolean) => {
    const params: Record<string, unknown> = { page_size: 200 }
    if (whId && !showAll) params.warehouse_id = whId
    const res = await wmsProductApi.list(params)
    setManualProducts(res.data.items)
  }

  const onManualWarehouseChange = (v: number) => {
    manualForm.setFieldsValue({ warehouse_id: v, product_id: undefined, serial_no: undefined })
    loadManualProducts(v, manualShowAll)
  }

  const onManualShowAllChange = (checked: boolean) => {
    setManualShowAll(checked)
    manualForm.setFieldsValue({ product_id: undefined, serial_no: undefined })
    loadManualProducts(manualForm.getFieldValue('warehouse_id'), checked)
  }

  const openManualAdd = async () => {
    setManualShowAll(false)
    manualForm.setFieldsValue({ warehouse_id: warehouseId, quantity: 1, inbound_at: dayjs() })
    await loadManualProducts(warehouseId ?? undefined, false)
    setManualVisible(true)
  }

  const submitManualAdd = async () => {
    const vals = await manualForm.validateFields()
    setManualLoading(true)
    try {
      const product = manualProducts.find(p => p.id === vals.product_id)
      const item = await wmsInboundApi.addItem(currentOrder!.id, {
        product_id: vals.product_id,
        warehouse_id: vals.warehouse_id,
        quantity: product?.enable_serial ? 1 : vals.quantity,
        serial_no: product?.enable_serial ? vals.serial_no : undefined,
        inbound_at: vals.inbound_at.toISOString(),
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
      const res = await wmsInboundApi.create({ supplier: supplier || undefined, operator: getCurrentUser() })
      setCurrentOrder({ ...res.data, items: [] })
    } finally {
      setLoading(false)
    }
  }

  const confirmOrder = async () => {
    if (!currentOrder?.items?.length) { message.warning('入库单为空'); return }
    Modal.confirm({
      title: '确认入库',
      content: '确认提交入库？提交后不可修改。',
      onOk: async () => {
        setLoading(true)
        try {
          await wmsInboundApi.confirm(currentOrder.id)
          message.success('入库成功')
          setCurrentOrder(null)
          setLastScan('')
          setSupplier('')
          setRemark('')
        } catch (e: unknown) {
          const err = e as { response?: { data?: { detail?: string } } }
          message.error(err.response?.data?.detail || '入库失败')
        } finally {
          setLoading(false)
        }
      }
    })
  }

  const removeItem = async (itemId: number) => {
    await wmsInboundApi.removeItem(currentOrder!.id, itemId)
    setCurrentOrder(prev => prev ? { ...prev, items: prev.items?.filter(i => i.id !== itemId) } : prev)
  }

  const supplierBlur = async () => {
    if (!currentOrder) return
    try { await wmsInboundApi.updateSupplier(currentOrder.id, supplier) } catch { }
  }

  const remarkBlur = async () => {
    if (!currentOrder) return
    try { await wmsInboundApi.updateRemark(currentOrder.id, remark) } catch { }
  }

  const fetchHistory = async (p = historyPage) => {
    setHistoryLoading(true)
    try {
      const res = await wmsInboundApi.list({ status: historyStatus || undefined, search: historySearch || undefined, page: p, page_size: 20 })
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
    const res = await wmsInboundApi.get(row.id)
    setDetailOrder(res.data)
  }

  const resumeDraft = async (row: Order) => {
    const res = await wmsInboundApi.get(row.id)
    const order = res.data
    setCurrentOrder(order)
    setSupplier(order.supplier || '')
    setRemark(order.remark || '')
    setLastScan('')
    setDetailVisible(false)
    setActiveTab('scan')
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
    { title: '入库仓库', dataIndex: ['warehouse', 'name'], width: 100 },
    { title: '数量', width: 80, align: 'center' as const, render: (_: unknown, r: OrderItem) => `${r.quantity} ${r.product.unit}` },
    {
      title: '入库时间', width: 140, align: 'center' as const,
      render: (_: unknown, r: OrderItem) => r.inboundAt ? new Date(r.inboundAt).toLocaleString('zh-CN') : '—',
    },
    {
      title: '操作', width: 70, align: 'center' as const,
      render: (_: unknown, r: OrderItem) => (
        <Button size="small" type="link" danger icon={<DeleteOutlined />} onClick={() => removeItem(r.id)} />
      ),
    },
  ]

  const historyColumns = [
    { title: '入库单号', dataIndex: 'orderNo', width: 160 },
    { title: '状态', dataIndex: 'status', width: 90, align: 'center' as const, render: (v: string) => <Tag color={STATUS_COLOR[v]}>{STATUS_LABEL[v]}</Tag> },
    { title: '供应商', dataIndex: 'supplier', render: (v: string) => v || '—' },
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
        <Title level={5} style={{ margin: 0 }}>扫码入库</Title>
        <div style={{ color: '#999', fontSize: 12 }}>WMS系统 / 扫码入库</div>
      </div>

      <Card size="small">
        <Tabs activeKey={activeTab} onChange={onTabChange} items={[
          { key: 'scan', label: '扫码入库' },
          { key: 'history', label: '入库历史' },
        ]} />

        {activeTab === 'scan' && (
          <>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
              <Select value={warehouseId} onChange={setWarehouseId} placeholder="选择仓库" style={{ width: 150 }}>
                {warehouses.map(w => <Option key={w.id} value={w.id}>{w.name}</Option>)}
              </Select>
              {!currentOrder ? (
                <Button type="primary" icon={<PlusOutlined />} loading={loading} onClick={createOrder}>
                  新建入库单
                </Button>
              ) : (
                <>
                  <Tag color="blue" style={{ fontSize: 14, padding: '4px 12px' }}>{currentOrder.orderNo}</Tag>
                  <AutoComplete
                    placeholder="供应商（可选，可输入新的或选择历史）" style={{ width: 220 }} value={supplier}
                    options={supplierOptions.map(s => ({ value: s }))}
                    filterOption={(input, option) => !!option?.value.toLowerCase().includes(input.toLowerCase())}
                    onChange={setSupplier} onBlur={supplierBlur} allowClear
                  />
                  <Input placeholder="备注（可选）" style={{ width: 200 }} value={remark}
                    onChange={e => setRemark(e.target.value)} onBlur={remarkBlur} allowClear
                  />
                  <Button icon={<CameraOutlined />} onClick={() => setScannerOpen(true)}>
                    摄像头扫码
                  </Button>
                  <Button icon={<EditOutlined />} onClick={openManualAdd}>
                    手动添加
                  </Button>
                  <Button type="primary" style={{ background: '#52c41a' }} loading={loading}
                    icon={<CheckOutlined />} onClick={confirmOrder}>
                    确认入库（{currentOrder.items?.length || 0} 条）
                  </Button>
                </>
              )}
            </div>

            {currentOrder && lastScan && (
              <Alert message={`最近扫描: ${lastScan}`} type="success" showIcon closable={false} style={{ marginBottom: 12 }} />
            )}

            {!currentOrder ? (
              <Empty description="点击「新建入库单」开始扫描入库" style={{ marginTop: 40 }}>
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
              <Input.Search placeholder="入库单号/供应商" style={{ width: 200 }} allowClear
                onSearch={v => { setHistorySearch(v); setHistoryPage(1); fetchHistory(1) }}
                onChange={e => !e.target.value && (setHistorySearch(''), setHistoryPage(1), fetchHistory(1))} />
              <Select value={historyStatus || undefined} onChange={v => { setHistoryStatus(v || ''); setHistoryPage(1); fetchHistory(1) }}
                placeholder="全部状态" style={{ width: 130 }} allowClear>
                <Option value="draft">草稿</Option>
                <Option value="confirmed">已确认</Option>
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

      {/* First-time serial registration dialog */}
      <Modal title="首次登记 — 请选择产品型号" open={registerVisible}
        onCancel={() => setRegisterVisible(false)}
        onOk={confirmRegister} okText="确认登记并入库" confirmLoading={registerLoading}>
        <div style={{ marginBottom: 12 }}>
          <Text type="secondary">序列号：</Text> <Text strong>{pendingSerial}</Text>
        </div>
        <Select showSearch placeholder="请选择产品型号" style={{ width: '100%' }}
          value={registerProductId} onChange={setRegisterProductId}
          optionFilterProp="label"
          options={allProducts.map(p => ({ value: p.id, label: `${p.name}（${p.sku}）` }))}
        />
      </Modal>

      {/* Manual (non-scan) item add */}
      <Modal title="手动添加入库明细" open={manualVisible}
        onCancel={() => setManualVisible(false)}
        onOk={submitManualAdd} okText="添加" confirmLoading={manualLoading}>
        <Form form={manualForm} layout="vertical">
          <Form.Item name="warehouse_id" label="入库仓库" rules={[{ required: true, message: '请选择仓库' }]}>
            <Select placeholder="选择仓库" onChange={onManualWarehouseChange}>
              {warehouses.map(w => <Option key={w.id} value={w.id}>{w.name}</Option>)}
            </Select>
          </Form.Item>
          <Form.Item label="物料" required style={{ marginBottom: 4 }}>
            <Form.Item name="product_id" noStyle rules={[{ required: true, message: '请选择物料' }]}>
              <Select showSearch placeholder="搜索并选择物料" optionFilterProp="label"
                options={manualProducts.map(p => ({
                  value: p.id,
                  label: `${p.name}（${p.sku}）${p.enable_serial ? ' [序列号追踪]' : ''}`,
                }))}
              />
            </Form.Item>
          </Form.Item>
          <div style={{ marginTop: -12, marginBottom: 16 }}>
            <Checkbox checked={manualShowAll} onChange={e => onManualShowAllChange(e.target.checked)}>
              显示全部物料（含该仓库暂无库存的，用于首次入库新品类）
            </Checkbox>
          </div>
          <Form.Item noStyle shouldUpdate={(prev, cur) => prev.product_id !== cur.product_id}>
            {({ getFieldValue }) => {
              const selected = manualProducts.find(p => p.id === getFieldValue('product_id'))
              if (selected?.enable_serial) {
                return (
                  <Form.Item name="serial_no" label="资产编号 / 序列号" rules={[{ required: true, message: '请输入资产编号' }]}>
                    <Input placeholder="该物料按序列号追踪，请填写唯一的资产编号" />
                  </Form.Item>
                )
              }
              return (
                <Form.Item name="quantity" label="数量" rules={[{ required: true, message: '请输入数量' }]}>
                  <InputNumber min={1} style={{ width: '100%' }} />
                </Form.Item>
              )
            }}
          </Form.Item>
          <Form.Item name="inbound_at" label="入库时间" rules={[{ required: true, message: '请选择入库时间' }]}>
            <DatePicker showTime style={{ width: '100%' }} />
          </Form.Item>
        </Form>
        <Text type="secondary" style={{ fontSize: 12 }}>
          按序列号追踪的物料每条记录对应一个资产编号，数量固定为1；按数量统计的物料可直接填数量。
        </Text>
      </Modal>

      {/* Order detail modal */}
      <Modal title="入库单详情" open={detailVisible} onCancel={() => setDetailVisible(false)}
        footer={detailOrder?.status === 'draft'
          ? <Button type="primary" onClick={() => resumeDraft(detailOrder)}>继续编辑</Button>
          : null}
        width={700}>
        {detailOrder && (
          <>
            <Space style={{ marginBottom: 12 }}>
              <Text>单号：<Text strong>{detailOrder.orderNo}</Text></Text>
              <Tag color={STATUS_COLOR[detailOrder.status]}>{STATUS_LABEL[detailOrder.status]}</Tag>
              <Text>供应商：{detailOrder.supplier || '—'}</Text>
              <Text>操作人：{detailOrder.operator || '—'}</Text>
              <Text>备注：{detailOrder.remark || '—'}</Text>
            </Space>
            <Table
              dataSource={detailOrder.items || []}
              columns={[
                { title: '条形码/序列号', width: 180, render: (_: unknown, r: OrderItem) => r.serialNo ? <><Tag color="orange" style={{ fontSize: 11 }}>序列号</Tag> {r.serialNo}</> : r.product.barcode || '—' },
                { title: '物料名称', dataIndex: ['product', 'name'] },
                { title: '仓库', dataIndex: ['warehouse', 'name'], width: 100 },
                { title: '数量', width: 80, align: 'center' as const, render: (_: unknown, r: OrderItem) => `${r.quantity} ${r.product.unit}` },
                {
                  title: '入库时间', width: 140, align: 'center' as const,
                  render: (_: unknown, r: OrderItem) => r.inboundAt ? new Date(r.inboundAt).toLocaleString('zh-CN') : '—',
                },
              ]}
              rowKey="id" size="small" pagination={false}
            />
          </>
        )}
      </Modal>

      {/* 摄像头扫码（条码+OCR文字识别） */}
      <ScannerModal
        open={scannerOpen}
        onClose={() => setScannerOpen(false)}
        onResult={(code) => {
          setScannerOpen(false)
          if (currentOrder) handleScan(code)
        }}
        title="摄像头扫码入库"
      />
    </div>
  )
}
