import { useState, useEffect } from 'react'
import {
  Card, Table, Button, Tag, Space, Select, Input, InputNumber, Empty,
  Modal, message, Typography, Tabs, Pagination, Switch
} from 'antd'
import { PlusOutlined, CameraOutlined, SendOutlined, ScanOutlined } from '@ant-design/icons'
import { wmsStocktakeApi, wmsWarehouseApi, wmsProductApi } from '../../api/modules'
import { useScanner } from '../../hooks/useScanner'
import { getUser } from '../../api/wmsAuthStorage'
import ScannerModal from '../../components/scanner/ScannerModal'

const { Title, Text } = Typography
const { Option } = Select

interface Warehouse { id: number; name: string }
interface Product { id: number; sku: string; name: string; unit?: string; barcode?: string }
interface QuantityLine {
  id: number; product: Product; systemQuantity: number
  countedQuantity: number | null; diff: number | null
  reason?: string | null; needsReview?: boolean; reviewed?: boolean
}
interface SerialLine {
  id: number; product: Product; serialNo: string; scanned: boolean
  reason?: string | null; needsReview?: boolean; reviewed?: boolean
}
interface StocktakeSession {
  id: number; sessionNo: string; warehouse?: Warehouse; status: string
  stocktakeType?: string
  operator?: string; createdAt: string; submittedAt?: string; confirmedAt?: string
  createdByUserId?: number; remark?: string
  quantityLines?: QuantityLine[]; serialLines?: SerialLine[]
}

const STATUS_COLOR: Record<string, string> = {
  draft: 'default', submitted: 'processing', confirmed: 'success', cancelled: 'error',
}
const STATUS_LABEL: Record<string, string> = {
  draft: '盘点中', submitted: '待确认', confirmed: '已确认', cancelled: '已作废',
}
const STOCKTAKE_TYPE_LABEL: Record<string, string> = {
  daily: '日常循环盘点', monthly: '月度盘点', quarterly: '季度专项盘点', annual: '年终全面盘点',
}
const STOCKTAKE_TYPE_COLOR: Record<string, string> = {
  daily: 'cyan', monthly: 'blue', quarterly: 'purple', annual: 'gold',
}

export default function WmsStocktake() {
  const [activeTab, setActiveTab] = useState('work')
  const [warehouses, setWarehouses] = useState<Warehouse[]>([])
  const [warehouseId, setWarehouseId] = useState<number | null>(null)
  const [stocktakeType, setStocktakeType] = useState('monthly')
  const [session, setSession] = useState<StocktakeSession | null>(null)
  const [loading, setLoading] = useState(false)
  const [scannerOpen, setScannerOpen] = useState(false)
  const [scanInput, setScanInput] = useState('')
  const [onlyUnscanned, setOnlyUnscanned] = useState(false)

  // 盘点范围：全盘 / 按物料类别抽盘 / 按物料勾选抽盘
  const [scopeMode, setScopeMode] = useState<'all' | 'category' | 'products'>('all')
  const [categories, setCategories] = useState<string[]>([])
  const [scopeCategory, setScopeCategory] = useState<string | undefined>(undefined)
  const [allProducts, setAllProducts] = useState<Product[]>([])
  const [scopeProductIds, setScopeProductIds] = useState<number[]>([])

  const [history, setHistory] = useState<StocktakeSession[]>([])
  const [historyTotal, setHistoryTotal] = useState(0)
  const [historyPage, setHistoryPage] = useState(1)
  const [historyLoading, setHistoryLoading] = useState(false)
  const [historyStatus, setHistoryStatus] = useState('')
  const [detailSession, setDetailSession] = useState<StocktakeSession | null>(null)
  const [detailVisible, setDetailVisible] = useState(false)

  useEffect(() => {
    wmsWarehouseApi.list().then(wRes => {
      const whs = wRes.data
      setWarehouses(whs)
      if (whs.length > 0) setWarehouseId(whs[0].id)
    })
    wmsProductApi.categories().then(r => setCategories(r.data))
    wmsProductApi.list({ page_size: 200 }).then(r => setAllProducts(r.data.items))
  }, [])

  useScanner(async (code) => {
    if (activeTab !== 'work') return
    if (!session || session.status !== 'draft') return
    await handleScan(code)
  })

  const createSession = async () => {
    if (!warehouseId) { message.warning('请先选择仓库'); return }
    if (scopeMode === 'category' && !scopeCategory) { message.warning('请选择要抽盘的物料类别'); return }
    if (scopeMode === 'products' && scopeProductIds.length === 0) { message.warning('请勾选要抽盘的物料'); return }
    setLoading(true)
    try {
      const scope = scopeMode === 'category' ? { category: scopeCategory }
        : scopeMode === 'products' ? { product_ids: scopeProductIds }
        : undefined
      const res = await wmsStocktakeApi.create(warehouseId, stocktakeType, scope)
      setSession(res.data)
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } }
      message.error(err.response?.data?.detail || '创建失败')
    } finally {
      setLoading(false)
    }
  }

  const handleScan = async (code: string) => {
    if (!session) return
    try {
      const res = await wmsStocktakeApi.scan(session.id, code)
      const updated = res.data
      if (updated.type === 'quantity') {
        setSession(prev => prev ? {
          ...prev,
          quantityLines: (prev.quantityLines || []).map(l => l.id === updated.id ? updated : l),
        } : prev)
        message.success({ content: `${updated.product.name} 实盘数量 +1（当前 ${updated.countedQuantity}）`, duration: 1.2 })
      } else {
        setSession(prev => prev ? {
          ...prev,
          serialLines: (prev.serialLines || []).map(l => l.id === updated.id ? updated : l),
        } : prev)
        message.success({ content: `已确认在位: ${code}`, duration: 1.2 })
      }
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } }
      message.error(err.response?.data?.detail || '扫码失败')
    }
  }

  const submitScan = () => {
    if (!scanInput.trim()) return
    handleScan(scanInput.trim())
    setScanInput('')
  }

  const updateCounted = async (line: QuantityLine, value: number | null) => {
    if (!session) return
    try {
      const res = await wmsStocktakeApi.updateQuantityLine(session.id, line.id, value, line.reason ?? undefined)
      const updated = res.data
      setSession(prev => prev ? {
        ...prev,
        quantityLines: (prev.quantityLines || []).map(l => l.id === updated.id ? updated : l),
      } : prev)
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } }
      message.error(err.response?.data?.detail || '保存失败')
    }
  }

  const updateReason = async (line: QuantityLine, reason: string) => {
    if (!session) return
    setSession(prev => prev ? {
      ...prev,
      quantityLines: (prev.quantityLines || []).map(l => l.id === line.id ? { ...l, reason } : l),
    } : prev)
    try {
      await wmsStocktakeApi.updateQuantityLine(session.id, line.id, line.countedQuantity, reason)
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } }
      message.error(err.response?.data?.detail || '保存失败')
    }
  }

  const updateSerialReason = async (line: SerialLine, reason: string) => {
    if (!session) return
    setSession(prev => prev ? {
      ...prev,
      serialLines: (prev.serialLines || []).map(l => l.id === line.id ? { ...l, reason } : l),
    } : prev)
    try {
      await wmsStocktakeApi.updateSerialLineReason(session.id, line.id, reason)
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } }
      message.error(err.response?.data?.detail || '保存失败')
    }
  }

  const reviewLine = async (target: StocktakeSession, kind: 'quantity' | 'serial', lineId: number) => {
    try {
      if (kind === 'quantity') await wmsStocktakeApi.reviewQuantityLine(target.id, lineId)
      else await wmsStocktakeApi.reviewSerialLine(target.id, lineId)
      message.success('已标记复核')
      const res = await wmsStocktakeApi.get(target.id)
      setDetailSession(res.data)
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } }
      message.error(err.response?.data?.detail || '操作失败')
    }
  }

  const submitSession = () => {
    if (!session) return
    Modal.confirm({
      title: '提交盘点结果',
      content: '提交后需管理员确认才会正式调整库存，提交后不可再修改盘点数据。',
      onOk: async () => {
        setLoading(true)
        try {
          await wmsStocktakeApi.submit(session.id)
          message.success('已提交，等待管理员确认')
          setSession(null)
        } catch (e: unknown) {
          const err = e as { response?: { data?: { detail?: string } } }
          message.error(err.response?.data?.detail || '提交失败')
        } finally {
          setLoading(false)
        }
      },
    })
  }

  const cancelSession = (target: StocktakeSession, fromDetail = false) => {
    Modal.confirm({
      title: '作废盘点单',
      content: '作废后本次盘点数据不会生效，且该仓库可以重新发起盘点。',
      onOk: async () => {
        try {
          await wmsStocktakeApi.cancel(target.id)
          message.success('已作废')
          if (fromDetail) setDetailVisible(false)
          if (session?.id === target.id) setSession(null)
          fetchHistory()
        } catch (e: unknown) {
          const err = e as { response?: { data?: { detail?: string } } }
          message.error(err.response?.data?.detail || '操作失败')
        }
      },
    })
  }

  const confirmSession = (target: StocktakeSession) => {
    Modal.confirm({
      title: '确认调整库存',
      content: '确认后将按盘点结果正式调整库存，此操作不可撤销。',
      onOk: async () => {
        try {
          await wmsStocktakeApi.confirm(target.id)
          message.success('已确认调整')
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
      const res = await wmsStocktakeApi.list({ status: historyStatus || undefined, page: p, page_size: 20 })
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

  const viewDetail = async (row: StocktakeSession) => {
    setDetailVisible(true)
    const res = await wmsStocktakeApi.get(row.id)
    setDetailSession(res.data)
  }

  const quantityColumns = [
    { title: '物料名称', dataIndex: ['product', 'name'], ellipsis: true },
    { title: '规格/单位', width: 80, render: (_: unknown, r: QuantityLine) => r.product.unit || '—' },
    { title: '系统数量', width: 90, align: 'center' as const, dataIndex: 'systemQuantity' },
    {
      title: '实盘数量', width: 130, align: 'center' as const,
      render: (_: unknown, r: QuantityLine) => (
        <InputNumber
          size="small" min={0} placeholder="与系统一致"
          value={r.countedQuantity ?? undefined}
          style={{ width: 100 }}
          onChange={v => updateCounted(r, v === null || v === undefined ? null : Number(v))}
        />
      ),
    },
    {
      title: '差异', width: 90, align: 'center' as const,
      render: (_: unknown, r: QuantityLine) => {
        if (r.diff === null || r.diff === undefined || r.diff === 0) return <Text type="secondary">—</Text>
        return (
          <Space size={4}>
            <Text type={r.diff > 0 ? 'success' : 'danger'}>{r.diff > 0 ? `+${r.diff}` : r.diff}</Text>
            {r.needsReview && <Tag color="orange" style={{ marginRight: 0 }}>大差异</Tag>}
          </Space>
        )
      },
    },
    {
      title: '差异原因', width: 200,
      render: (_: unknown, r: QuantityLine) => {
        if (r.diff === null || r.diff === undefined || r.diff === 0) return <Text type="secondary">—</Text>
        return (
          <Input
            size="small" placeholder="请说明原因（如计量误差、确实丢失）"
            defaultValue={r.reason || ''}
            onBlur={e => e.target.value !== (r.reason || '') && updateReason(r, e.target.value)}
          />
        )
      },
    },
  ]

  const serialColumns = [
    { title: '物料名称', dataIndex: ['product', 'name'], ellipsis: true },
    { title: '序列号', dataIndex: 'serialNo', width: 180 },
    {
      title: '状态', width: 90, align: 'center' as const,
      render: (_: unknown, r: SerialLine) => r.scanned
        ? <Tag color="success">已核对</Tag>
        : <Tag color="warning">未扫到</Tag>,
    },
    {
      title: '原因', width: 200,
      render: (_: unknown, r: SerialLine) => r.scanned ? <Text type="secondary">—</Text> : (
        <Input
          size="small" placeholder="请说明原因（如借出未登记、确实丢失）"
          defaultValue={r.reason || ''}
          onBlur={e => e.target.value !== (r.reason || '') && updateSerialReason(r, e.target.value)}
        />
      ),
    },
  ]

  const historyColumns = [
    { title: '盘点单号', dataIndex: 'sessionNo', width: 160 },
    { title: '仓库', render: (_: unknown, r: StocktakeSession) => r.warehouse?.name || '—', width: 120 },
    {
      title: '类型', width: 110, align: 'center' as const,
      render: (_: unknown, r: StocktakeSession) => r.stocktakeType
        ? <Tag color={STOCKTAKE_TYPE_COLOR[r.stocktakeType]}>{STOCKTAKE_TYPE_LABEL[r.stocktakeType]}</Tag>
        : '—',
    },
    { title: '状态', dataIndex: 'status', width: 90, align: 'center' as const, render: (v: string) => <Tag color={STATUS_COLOR[v]}>{STATUS_LABEL[v]}</Tag> },
    { title: '操作人', dataIndex: 'operator', width: 90 },
    { title: '创建时间', dataIndex: 'createdAt', width: 160, render: (v: string) => new Date(v).toLocaleString('zh-CN') },
    { title: '操作', width: 80, render: (_: unknown, r: StocktakeSession) => <Button size="small" type="link" onClick={() => viewDetail(r)}>详情</Button> },
  ]

  const visibleSerialLines = (session?.serialLines || []).filter(l => !onlyUnscanned || !l.scanned)

  return (
    <div style={{ padding: 24 }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={5} style={{ margin: 0 }}>库存盘点</Title>
        <div style={{ color: '#999', fontSize: 12 }}>WMS系统 / 库存盘点</div>
      </div>

      <Card size="small">
        <Tabs activeKey={activeTab} onChange={onTabChange} items={[
          { key: 'work', label: '盘点作业' },
          { key: 'history', label: '盘点历史' },
        ]} />

        {activeTab === 'work' && (
          <>
            {!session ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginBottom: 16 }}>
                <Space wrap>
                  <Select value={warehouseId} onChange={setWarehouseId} placeholder="选择要盘点的仓库" style={{ width: 220 }}>
                    {warehouses.map(w => <Option key={w.id} value={w.id}>{w.name}</Option>)}
                  </Select>
                  <Select value={stocktakeType} onChange={setStocktakeType} style={{ width: 150 }}>
                    {Object.entries(STOCKTAKE_TYPE_LABEL).map(([v, label]) => (
                      <Option key={v} value={v}>{label}</Option>
                    ))}
                  </Select>
                  <Select value={scopeMode} onChange={setScopeMode} style={{ width: 160 }}>
                    <Option value="all">全盘（该仓库全部）</Option>
                    <Option value="category">按类别抽盘</Option>
                    <Option value="products">按物料勾选抽盘</Option>
                  </Select>
                  {scopeMode === 'category' && (
                    <Select value={scopeCategory} onChange={setScopeCategory} placeholder="选择要抽盘的物料类别" style={{ width: 200 }} allowClear>
                      {categories.map(c => <Option key={c} value={c}>{c}</Option>)}
                    </Select>
                  )}
                  <Button type="primary" icon={<PlusOutlined />} loading={loading} onClick={createSession}>
                    新建盘点单
                  </Button>
                </Space>
                {scopeMode === 'products' && (
                  <Select
                    mode="multiple" value={scopeProductIds} onChange={setScopeProductIds}
                    placeholder="搜索并勾选要抽盘的物料（可多选）" style={{ width: '100%', maxWidth: 640 }}
                    optionFilterProp="label"
                    options={allProducts.map(p => ({ value: p.id, label: `${p.name}（${p.sku}）` }))}
                  />
                )}
              </div>
            ) : null}
            <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
              {session && (
                <>
                  <Tag color="blue" style={{ fontSize: 14, padding: '4px 12px' }}>{session.sessionNo}</Tag>
                  {session.stocktakeType && (
                    <Tag color={STOCKTAKE_TYPE_COLOR[session.stocktakeType]}>{STOCKTAKE_TYPE_LABEL[session.stocktakeType]}</Tag>
                  )}
                  <Text>仓库：{session.warehouse?.name}</Text>
                  <Input
                    placeholder="扫描或输入序列号后回车"
                    style={{ width: 220 }}
                    value={scanInput}
                    onChange={e => setScanInput(e.target.value)}
                    onPressEnter={submitScan}
                    prefix={<ScanOutlined />}
                  />
                  <Button icon={<CameraOutlined />} onClick={() => setScannerOpen(true)}>摄像头扫码</Button>
                  <Button type="primary" style={{ background: '#ff7a00' }} loading={loading}
                    icon={<SendOutlined />} onClick={submitSession}>
                    提交盘点
                  </Button>
                  <Button danger onClick={() => cancelSession(session)}>作废</Button>
                </>
              )}
            </div>

            {!session ? (
              <Empty description="选择仓库并新建盘点单开始盘点" style={{ marginTop: 40 }} />
            ) : (
              <>
                {session.quantityLines && session.quantityLines.length > 0 && (
                  <>
                    <Text strong style={{ display: 'block', marginBottom: 4 }}>数量类物料</Text>
                    <Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 8 }}>
                      也可以逐件扫条形码，每扫一次实盘数量自动+1，跟手动填数量二选一
                    </Text>
                    <Table dataSource={session.quantityLines} columns={quantityColumns}
                      rowKey="id" size="small" pagination={false} style={{ marginBottom: 20 }} />
                  </>
                )}
                {session.serialLines && session.serialLines.length > 0 && (
                  <>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
                      <Text strong>序列号类设备</Text>
                      <Switch size="small" checked={onlyUnscanned} onChange={setOnlyUnscanned} />
                      <Text type="secondary" style={{ fontSize: 12 }}>只看未扫到</Text>
                    </div>
                    <Table dataSource={visibleSerialLines} columns={serialColumns}
                      rowKey="id" size="small" pagination={false} />
                  </>
                )}
                {(!session.quantityLines || session.quantityLines.length === 0) &&
                  (!session.serialLines || session.serialLines.length === 0) && (
                  <Empty description="该仓库当前没有库存记录" />
                )}
              </>
            )}
          </>
        )}

        {activeTab === 'history' && (
          <>
            <div style={{ display: 'flex', gap: 12, marginBottom: 12 }}>
              <Select value={historyStatus || undefined} onChange={v => { setHistoryStatus(v || ''); setHistoryPage(1); fetchHistory(1) }}
                placeholder="全部状态" style={{ width: 130 }} allowClear>
                <Option value="draft">盘点中</Option>
                <Option value="submitted">待确认</Option>
                <Option value="confirmed">已确认</Option>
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

      <Modal title="盘点单详情" open={detailVisible} onCancel={() => setDetailVisible(false)}
        footer={null} width={760}>
        {detailSession && (
          <>
            <Space style={{ marginBottom: 12 }} wrap>
              <Text>单号：<Text strong>{detailSession.sessionNo}</Text></Text>
              <Tag color={STATUS_COLOR[detailSession.status]}>{STATUS_LABEL[detailSession.status]}</Tag>
              {detailSession.stocktakeType && (
                <Tag color={STOCKTAKE_TYPE_COLOR[detailSession.stocktakeType]}>{STOCKTAKE_TYPE_LABEL[detailSession.stocktakeType]}</Tag>
              )}
              <Text>仓库：{detailSession.warehouse?.name || '—'}</Text>
              <Text>盘点人：{detailSession.operator || '—'}</Text>
            </Space>

            {(() => {
              const pendingReview = [
                ...(detailSession.quantityLines || []).filter(l => l.needsReview && !l.reviewed),
                ...(detailSession.serialLines || []).filter(l => l.needsReview && !l.reviewed),
              ]
              return detailSession.status === 'submitted' && pendingReview.length > 0 && (
                <div style={{ background: '#fff7e6', border: '1px solid #ffd591', borderRadius: 6, padding: '8px 12px', marginBottom: 16, fontSize: 12, color: '#873800' }}>
                  有 {pendingReview.length} 条大差异尚未复核，需逐条点击"标记已复核"后才能确认调整。
                </div>
              )
            })()}

            {detailSession.quantityLines && detailSession.quantityLines.length > 0 && (
              <>
                <Text strong style={{ display: 'block', marginBottom: 8 }}>数量类物料</Text>
                <Table
                  dataSource={detailSession.quantityLines}
                  columns={[
                    { title: '物料名称', dataIndex: ['product', 'name'] },
                    { title: '系统数量', width: 90, align: 'center' as const, dataIndex: 'systemQuantity' },
                    { title: '实盘数量', width: 90, align: 'center' as const, render: (_: unknown, r: QuantityLine) => r.countedQuantity ?? <Text type="secondary">未填</Text> },
                    {
                      title: '差异', width: 90, align: 'center' as const,
                      render: (_: unknown, r: QuantityLine) => !r.diff
                        ? <Text type="secondary">—</Text>
                        : <Text type={r.diff > 0 ? 'success' : 'danger'}>{r.diff > 0 ? `+${r.diff}` : r.diff}</Text>,
                    },
                    { title: '原因', dataIndex: 'reason', render: (v: string) => v || <Text type="secondary">—</Text> },
                    {
                      title: '复核', width: 130, align: 'center' as const,
                      render: (_: unknown, r: QuantityLine) => {
                        if (!r.needsReview) return <Text type="secondary">—</Text>
                        if (r.reviewed) return <Tag color="success">已复核</Tag>
                        if (detailSession.status === 'submitted' && getUser()?.isAdmin) {
                          return <Button size="small" onClick={() => reviewLine(detailSession, 'quantity', r.id)}>标记已复核</Button>
                        }
                        return <Tag color="orange">待复核</Tag>
                      },
                    },
                  ]}
                  rowKey="id" size="small" pagination={false} style={{ marginBottom: 20 }}
                />
              </>
            )}

            {detailSession.serialLines && detailSession.serialLines.length > 0 && (
              <>
                <Text strong style={{ display: 'block', marginBottom: 8 }}>序列号类设备</Text>
                <Table
                  dataSource={detailSession.serialLines}
                  columns={[
                    { title: '物料名称', dataIndex: ['product', 'name'] },
                    { title: '序列号', dataIndex: 'serialNo', width: 160 },
                    {
                      title: '状态', width: 90, align: 'center' as const,
                      render: (_: unknown, r: SerialLine) => r.scanned
                        ? <Tag color="success">已核对</Tag>
                        : <Tag color="error">盘亏</Tag>,
                    },
                    { title: '原因', dataIndex: 'reason', render: (v: string) => v || <Text type="secondary">—</Text> },
                    {
                      title: '复核', width: 130, align: 'center' as const,
                      render: (_: unknown, r: SerialLine) => {
                        if (!r.needsReview) return <Text type="secondary">—</Text>
                        if (r.reviewed) return <Tag color="success">已复核</Tag>
                        if (detailSession.status === 'submitted' && getUser()?.isAdmin) {
                          return <Button size="small" onClick={() => reviewLine(detailSession, 'serial', r.id)}>标记已复核</Button>
                        }
                        return <Tag color="orange">待复核</Tag>
                      },
                    },
                  ]}
                  rowKey="id" size="small" pagination={false}
                />
              </>
            )}

            <div style={{ marginTop: 16, textAlign: 'right' }}>
              <Space>
                {(detailSession.status === 'draft' || detailSession.status === 'submitted') &&
                  (getUser()?.isAdmin || getUser()?.id === detailSession.createdByUserId) && (
                    <Button danger onClick={() => cancelSession(detailSession, true)}>作废</Button>
                  )}
                {detailSession.status === 'submitted' && getUser()?.isAdmin && (
                  <Button type="primary" onClick={() => confirmSession(detailSession)}>确认调整</Button>
                )}
              </Space>
            </div>
          </>
        )}
      </Modal>

      <ScannerModal
        open={scannerOpen}
        onClose={() => setScannerOpen(false)}
        onResult={(code) => {
          setScannerOpen(false)
          if (session) handleScan(code)
        }}
        title="摄像头扫码盘点"
      />
    </div>
  )
}
