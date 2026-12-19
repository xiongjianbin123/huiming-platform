import { useState, useEffect, useRef, useCallback, cloneElement } from 'react'
import type { ReactElement } from 'react'
import { Card, Table, Button, Tag, Space, Form, Input, InputNumber, Drawer, Popconfirm, message, Typography, Switch, DatePicker, Select, Checkbox, Descriptions } from 'antd'
import { PlusOutlined, SearchOutlined, ReloadOutlined, DownloadOutlined, UploadOutlined } from '@ant-design/icons'
import { wmsProductApi, wmsInventoryApi, wmsWarehouseApi } from '../../api/modules'
import ProductOrdersPanel from '../../components/wms/ProductOrdersPanel'
import dayjs from 'dayjs'

const { Title } = Typography
const { Option } = Select

interface Product {
  id: number
  sku: string
  name: string
  category?: string
  subcategory?: string
  brand?: string
  supplier?: string
  purchase_date?: string
  location?: string
  ownership?: string
  unit: string
  unit_price?: number
  spec_params?: string
  project?: string
  remark?: string
  min_stock: number
  max_stock?: number | null
  enable_serial: boolean
  barcode?: string
}

const OWNERSHIP_OPTIONS = ['购买', '租赁', '借用', '自制', '其他']

const COLUMN_ORDER_KEY = 'wms_products_column_order'
const COLUMN_WIDTH_KEY = 'wms_products_column_width'
const DEFAULT_COLUMN_ORDER = [
  'category', 'subcategory', 'name', 'brand', 'sku', 'barcode', 'supplier', 'unit_price',
  'purchase_date', 'location', 'ownership', 'project', 'spec_params', 'remark', 'enable_serial', 'serial_count',
]
const DEFAULT_WIDTHS: Record<string, number> = {
  category: 100, subcategory: 100, name: 150, brand: 90, sku: 120, barcode: 130, supplier: 130,
  unit_price: 90, purchase_date: 100, location: 100, ownership: 90, project: 110,
  spec_params: 150, remark: 130, enable_serial: 110, serial_count: 90,
}

function ResizableHeaderCell(props: any) {
  const { columnKey, onDragStartCol, onDropCol, onResizeStart, children, style, ...restProps } = props
  if (!columnKey) return <th {...restProps} style={style}>{children}</th>
  return (
    <th
      {...restProps}
      draggable
      onDragStart={() => onDragStartCol(columnKey)}
      onDragOver={(e: React.DragEvent) => e.preventDefault()}
      onDrop={(e: React.DragEvent) => { e.preventDefault(); onDropCol(columnKey) }}
      style={{ ...style, position: 'relative', cursor: 'move', userSelect: 'none' }}
    >
      {children}
      <span
        draggable={false}
        onMouseDown={(e: React.MouseEvent) => onResizeStart(e, columnKey)}
        onClick={(e: React.MouseEvent) => e.stopPropagation()}
        className="col-resize-handle"
        style={{
          position: 'absolute', right: -4, top: 0, bottom: 0, width: 8,
          cursor: 'col-resize', zIndex: 10, display: 'flex', justifyContent: 'center',
        }}
      >
        <span style={{ width: 1, height: '60%', margin: 'auto 0', background: '#d9d9d9' }} />
      </span>
    </th>
  )
}

interface Serial { id: number; serialNo: string; status: string; warehouse?: { name: string } }

function SerialTable({ productId }: { productId: number }) {
  const [serials, setSerials] = useState<Serial[]>([])
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    wmsInventoryApi.serials(productId, { limit: 500 })
      .then(r => setSerials(r.data))
      .finally(() => setLoading(false))
  }, [productId])
  const statusColor = (s: string) => s === 'in_stock' ? 'green' : s === 'out_stock' ? 'red' : 'default'
  const statusLabel = (s: string) => s === 'in_stock' ? '在库' : s === 'out_stock' ? '已出库' : s
  return (
    <Table
      dataSource={serials} rowKey="id" loading={loading} size="small"
      pagination={false}
      style={{ marginLeft: 48, marginBottom: 8, maxWidth: 600 }}
      columns={[
        { title: '资产编号', dataIndex: 'serialNo', width: 220 },
        { title: '状态', dataIndex: 'status', width: 90,
          render: (v: string) => <Tag color={statusColor(v)}>{statusLabel(v)}</Tag> },
        { title: '存放仓库', dataIndex: 'warehouse', width: 150,
          render: (v: { name: string } | null) => v?.name || '-' },
      ]}
    />
  )
}

function OptionalField({
  label, tip, checked, onCheckedChange, name, children,
}: {
  label: string; tip?: string; checked: boolean; onCheckedChange: (v: boolean) => void
  name: string; children: ReactElement<{ disabled?: boolean }>
}) {
  return (
    <Form.Item label={label}>
      <Space direction="vertical" style={{ width: '100%' }}>
        <Checkbox checked={checked} onChange={e => onCheckedChange(e.target.checked)}>
          {tip || `记录${label}`}
        </Checkbox>
        <Form.Item name={name} noStyle>
          {cloneElement(children, { disabled: !checked })}
        </Form.Item>
      </Space>
    </Form.Item>
  )
}

export default function WmsProducts() {
  const [data, setData] = useState<Product[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)
  const [loading, setLoading] = useState(false)
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [editRecord, setEditRecord] = useState<Product | null>(null)
  const [searchForm] = Form.useForm()
  const [editForm] = Form.useForm()
  const [importing, setImporting] = useState(false)
  const [categories, setCategories] = useState<string[]>([])
  const [warehouses, setWarehouses] = useState<{ id: number; name: string }[]>([])
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [ordersRecord, setOrdersRecord] = useState<Product | null>(null)
  const [detailRecord, setDetailRecord] = useState<Product | null>(null)
  const [hasPurchaseDate, setHasPurchaseDate] = useState(false)
  const [hasLocation, setHasLocation] = useState(false)
  const [hasSubcategory, setHasSubcategory] = useState(false)
  const [hasProject, setHasProject] = useState(false)
  const [hasSpecParams, setHasSpecParams] = useState(false)
  const [hasRemark, setHasRemark] = useState(false)
  const [columnOrder, setColumnOrder] = useState<string[]>(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(COLUMN_ORDER_KEY) || 'null')
      if (Array.isArray(saved) && DEFAULT_COLUMN_ORDER.every(k => saved.includes(k))) return saved
    } catch { /* ignore */ }
    return DEFAULT_COLUMN_ORDER
  })
  const [columnWidths, setColumnWidths] = useState<Record<string, number>>(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(COLUMN_WIDTH_KEY) || 'null')
      if (saved && typeof saved === 'object') return saved
    } catch { /* ignore */ }
    return {}
  })
  const dragKeyRef = useRef<string | null>(null)
  const resizingRef = useRef<{ key: string; startX: number } | null>(null)

  useEffect(() => {
    localStorage.setItem(COLUMN_ORDER_KEY, JSON.stringify(columnOrder))
  }, [columnOrder])
  useEffect(() => {
    localStorage.setItem(COLUMN_WIDTH_KEY, JSON.stringify(columnWidths))
  }, [columnWidths])

  const handleDragStartCol = useCallback((key: string) => { dragKeyRef.current = key }, [])
  const handleDropCol = useCallback((key: string) => {
    const from = dragKeyRef.current
    dragKeyRef.current = null
    if (!from || from === key) return
    setColumnOrder(prev => {
      if (!prev.includes(from) || !prev.includes(key)) return prev
      const next = [...prev]
      const fromIdx = next.indexOf(from)
      const toIdx = next.indexOf(key)
      next.splice(fromIdx, 1)
      next.splice(toIdx, 0, from)
      return next
    })
  }, [])
  const handleResizeStart = useCallback((e: React.MouseEvent, key: string) => {
    e.stopPropagation()
    e.preventDefault()
    resizingRef.current = { key, startX: e.clientX }
    const onMove = (ev: MouseEvent) => {
      if (!resizingRef.current) return
      const delta = ev.clientX - resizingRef.current.startX
      resizingRef.current.startX = ev.clientX
      const activeKey = resizingRef.current.key
      setColumnWidths(prev => {
        const current = prev[activeKey] ?? DEFAULT_WIDTHS[activeKey] ?? 100
        return { ...prev, [activeKey]: Math.max(60, current + delta) }
      })
    }
    const onUp = () => {
      resizingRef.current = null
      document.removeEventListener('mousemove', onMove)
      document.removeEventListener('mouseup', onUp)
    }
    document.addEventListener('mousemove', onMove)
    document.addEventListener('mouseup', onUp)
  }, [])

  const fetchData = async (p = page, extra?: Record<string, unknown>, ps = pageSize) => {
    setLoading(true)
    try {
      const vals = searchForm.getFieldsValue()
      const res = await wmsProductApi.list({
        page: p, page_size: ps, search: vals.search, category: vals.category, warehouse_id: vals.warehouse_id, ...extra,
      })
      setData(res.data.items)
      setTotal(res.data.total)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    fetchData()
    wmsProductApi.categories().then(r => setCategories(r.data))
    wmsWarehouseApi.list().then(r => setWarehouses(r.data))
  }, [])

  const onSearch = () => { setPage(1); fetchData(1) }
  const onReset = () => { searchForm.resetFields(); setPage(1); fetchData(1, { search: undefined, category: undefined, warehouse_id: undefined }) }

  const openCreate = () => {
    setEditRecord(null)
    editForm.resetFields()
    editForm.setFieldsValue({ unit: '台', min_stock: 0, enable_serial: false })
    setHasPurchaseDate(false)
    setHasLocation(false)
    setHasSubcategory(false)
    setHasProject(false)
    setHasSpecParams(false)
    setHasRemark(false)
    setDrawerOpen(true)
  }

  const openEdit = (r: Product) => {
    setEditRecord(r)
    editForm.setFieldsValue({
      ...r,
      purchase_date: r.purchase_date ? dayjs(r.purchase_date) : null,
    })
    setHasPurchaseDate(!!r.purchase_date)
    setHasLocation(!!r.location)
    setHasSubcategory(!!r.subcategory)
    setHasProject(!!r.project)
    setHasSpecParams(!!r.spec_params)
    setHasRemark(!!r.remark)
    setDrawerOpen(true)
  }

  const onSave = async () => {
    const vals = await editForm.validateFields()
    const payload = {
      ...vals,
      purchase_date: vals.purchase_date ? vals.purchase_date.format('YYYY-MM-DD') : null,
    }
    try {
      if (editRecord) {
        await wmsProductApi.update(editRecord.id, payload)
        message.success('更新成功')
      } else {
        await wmsProductApi.create(payload)
        message.success('创建成功')
      }
      setDrawerOpen(false)
      fetchData()
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } } }
      message.error(err.response?.data?.detail || '保存失败，条形码可能已被其他物料使用')
    }
  }

  const onDelete = async (row: Product) => {
    try {
      await wmsProductApi.remove(row.id)
      message.success('已删除')
      fetchData()
    } catch {
      const refs = await wmsProductApi.references(row.id).catch(() => null)
      if (refs) {
        const d = refs.data
        const parts: string[] = []
        if (d.serials > 0) parts.push(`资产编号 ${d.serials} 条`)
        if (d.inventory > 0) parts.push(`库存记录 ${d.inventory} 条`)
        if (d.inbound_items > 0) parts.push(`入库明细 ${d.inbound_items} 条`)
        if (d.outbound_items > 0) parts.push(`出库明细 ${d.outbound_items} 条`)
        message.error(`无法删除，存在关联数据：${parts.join('、')}`)
      } else {
        message.error('删除失败')
      }
    }
  }

  const onDownloadTemplate = async () => {
    const res = await wmsProductApi.downloadTemplate()
    const url = URL.createObjectURL(new Blob([res.data]))
    const a = document.createElement('a')
    a.href = url
    a.download = '物料导入模板.xlsx'
    a.click()
    URL.revokeObjectURL(url)
  }

  const onImportFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setImporting(true)
    try {
      const res = await wmsProductApi.importExcel(file)
      message.success(res.data.message)
      fetchData()
    } catch (err: unknown) {
      const e = err as { response?: { data?: { detail?: string } } }
      message.error(e.response?.data?.detail || '导入失败')
    } finally {
      setImporting(false)
      if (fileInputRef.current) fileInputRef.current.value = ''
    }
  }

  const columnDefs: Record<string, any> = {
    category: { key: 'category', title: '物料类型', dataIndex: 'category', width: 100, ellipsis: true },
    subcategory: { key: 'subcategory', title: '二级分类', dataIndex: 'subcategory', width: 100, ellipsis: true },
    name: {
      key: 'name', title: '物料名称', dataIndex: 'name', width: 150, ellipsis: true,
      render: (v: string, r: Product) => <Button type="link" size="small" style={{ padding: 0, height: 'auto' }} onClick={() => setOrdersRecord(r)}>{v}</Button>,
    },
    brand: { key: 'brand', title: '品牌', dataIndex: 'brand', width: 90, ellipsis: true },
    sku: { key: 'sku', title: '型号', dataIndex: 'sku', width: 120, ellipsis: true },
    barcode: {
      key: 'barcode', title: '条形码', dataIndex: 'barcode', width: 130, ellipsis: true,
      render: (v: string) => v || <span style={{ color: '#ccc' }}>-</span>,
    },
    supplier: { key: 'supplier', title: '供应商', dataIndex: 'supplier', width: 130, ellipsis: true },
    unit_price: {
      key: 'unit_price', title: '单价', dataIndex: 'unit_price', width: 90, align: 'right' as const,
      render: (v: number) => v != null ? `¥${v}` : <span style={{ color: '#ccc' }}>-</span>,
    },
    purchase_date: { key: 'purchase_date', title: '购买时间', dataIndex: 'purchase_date', width: 100 },
    location: { key: 'location', title: '使用地点', dataIndex: 'location', width: 100, ellipsis: true },
    ownership: { key: 'ownership', title: '拥有方式', dataIndex: 'ownership', width: 90 },
    project: { key: 'project', title: '归属项目', dataIndex: 'project', width: 110, ellipsis: true },
    spec_params: { key: 'spec_params', title: '规格参数', dataIndex: 'spec_params', width: 150, ellipsis: true },
    remark: { key: 'remark', title: '备注', dataIndex: 'remark', width: 130, ellipsis: true },
    enable_serial: {
      key: 'enable_serial', title: '资产编号追踪', dataIndex: 'enable_serial', width: 110, align: 'center' as const,
      render: (v: boolean) => <Tag color={v ? 'green' : 'default'}>{v ? '已启用' : '未启用'}</Tag>,
    },
    serial_count: {
      key: 'serial_count', title: '资产数量', dataIndex: 'serial_count', width: 90, align: 'center' as const,
      render: (v: number) => v > 0 ? <Tag color="blue">{v} 台</Tag> : <span style={{ color: '#ccc' }}>-</span>,
    },
  }
  const actionColumn = {
    title: '操作', width: 150, fixed: 'right' as const,
    render: (_: unknown, r: Product) => (
      <Space size={4}>
        <Button size="small" type="link" onClick={() => setDetailRecord(r)}>详情</Button>
        <Button size="small" type="link" onClick={() => openEdit(r)}>编辑</Button>
        <Popconfirm title="确认删除？" onConfirm={() => onDelete(r)}>
          <Button size="small" type="link" danger>删除</Button>
        </Popconfirm>
      </Space>
    ),
  }
  const columns = [
    ...columnOrder.map(k => ({
      ...columnDefs[k],
      width: columnWidths[k] ?? columnDefs[k].width,
      onHeaderCell: () => ({
        columnKey: k,
        onDragStartCol: handleDragStartCol,
        onDropCol: handleDropCol,
        onResizeStart: handleResizeStart,
      }),
    })),
    actionColumn,
  ]

  return (
    <div style={{ padding: 24 }}>
      <div style={{ marginBottom: 16 }}>
        <Title level={5} style={{ margin: 0 }}>物料管理</Title>
        <div style={{ color: '#999', fontSize: 12 }}>WMS系统 / 物料管理</div>
      </div>

      <Card size="small" style={{ marginBottom: 12 }}>
        <Form form={searchForm} layout="inline">
          <Form.Item name="search">
            <Input placeholder="物料名称/型号/品牌/供应商" style={{ width: 220 }} allowClear />
          </Form.Item>
          <Form.Item name="category">
            <Select placeholder="全部物料类型" style={{ width: 160 }} allowClear onChange={onSearch}>
              {categories.map(c => <Option key={c} value={c}>{c}</Option>)}
            </Select>
          </Form.Item>
          <Form.Item name="warehouse_id">
            <Select placeholder="全部仓库" style={{ width: 160 }} allowClear onChange={onSearch}>
              {warehouses.map(w => <Option key={w.id} value={w.id}>{w.name}</Option>)}
            </Select>
          </Form.Item>
          <Form.Item>
            <Space>
              <Button type="primary" icon={<SearchOutlined />} onClick={onSearch}>查询</Button>
              <Button icon={<ReloadOutlined />} onClick={onReset}>重置</Button>
              <Button icon={<DownloadOutlined />} onClick={onDownloadTemplate}>下载模板</Button>
              <Button icon={<UploadOutlined />} loading={importing} onClick={() => fileInputRef.current?.click()}>批量导入</Button>
              <input ref={fileInputRef} type="file" accept=".xlsx,.xls" style={{ display: 'none' }} onChange={onImportFile} />
              <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>新增物料</Button>
            </Space>
          </Form.Item>
        </Form>
      </Card>

      <Card size="small">
        <Table dataSource={data} columns={columns} rowKey="id" loading={loading}
          scroll={{ x: 2000 }} size="small" tableLayout="fixed"
          components={{ header: { cell: ResizableHeaderCell } }}
          expandable={{
            expandedRowRender: (r: Product) => <SerialTable productId={r.id} />,
            rowExpandable: (r: Product) => r.enable_serial,
          }}
          pagination={{
            current: page, pageSize, total, showTotal: t => `共 ${t} 条`, showSizeChanger: true,
            onChange: (p, ps) => {
              if (ps !== pageSize) { setPageSize(ps); setPage(1); fetchData(1, undefined, ps) }
              else { setPage(p); fetchData(p) }
            },
          }}
        />
      </Card>

      <Drawer
        title={editRecord ? '编辑物料' : '新增物料'}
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
          <Form.Item name="name" label="物料名称" rules={[{ required: true, message: '请输入物料名称' }]}>
            <Input placeholder="如 激光扫码枪" />
          </Form.Item>
          <Form.Item name="sku" label="型号" rules={[{ required: true, message: '请输入型号' }]}>
            <Input placeholder="如 HH660-R" />
          </Form.Item>
          <Form.Item
            name="barcode" label="条形码"
            extra="留空且下方选了仓库时自动生成：仓库编号2位 + 该仓库内流水号5位，如供货类库存(WH-04)第1条为 0400001，每个仓库流水号各自计数"
          >
            <Input placeholder="留空则根据下方仓库自动生成，需保证不重复" allowClear />
          </Form.Item>
          <Form.Item name="enable_serial" label="资产编号追踪" valuePropName="checked">
            <Switch checkedChildren="每台单独追踪" unCheckedChildren="按数量统计" />
          </Form.Item>
          <Form.Item name="warehouse_id" label="所属仓库" tooltip="仅用于条形码留空时自动生成条形码前缀，不代表物料只能存放在这个仓库"
            rules={editRecord ? [] : [{ required: true, message: '请选择所属仓库' }]}>
            <Select placeholder="选择仓库（用于自动生成条形码）">
              {warehouses.map(w => <Option key={w.id} value={w.id}>{w.name}</Option>)}
            </Select>
          </Form.Item>
          <Form.Item name="category" label="物料类型">
            <Input placeholder="如 IT设备、生产设备" />
          </Form.Item>
          <OptionalField label="二级分类" name="subcategory" checked={hasSubcategory}
            onCheckedChange={v => { setHasSubcategory(v); if (!v) editForm.setFieldValue('subcategory', null) }}>
            <Input placeholder="如 扫描设备、打印设备" />
          </OptionalField>
          <Form.Item name="brand" label="品牌">
            <Input placeholder="如 霍尼韦尔、斑马" />
          </Form.Item>
          <Form.Item name="supplier" label="供应商">
            <Input placeholder="供应商名称" />
          </Form.Item>
          <Form.Item name="unit_price" label="单价">
            <InputNumber min={0} style={{ width: '100%' }} prefix="¥" placeholder="如 199.00" />
          </Form.Item>
          <Form.Item name="ownership" label="拥有方式">
            <Select allowClear placeholder="请选择">
              {OWNERSHIP_OPTIONS.map(o => <Option key={o} value={o}>{o}</Option>)}
            </Select>
          </Form.Item>
          <OptionalField label="购买时间" tip="记录购买时间" name="purchase_date" checked={hasPurchaseDate}
            onCheckedChange={v => { setHasPurchaseDate(v); if (!v) editForm.setFieldValue('purchase_date', null) }}>
            <DatePicker style={{ width: '100%' }} placeholder="选择日期" />
          </OptionalField>
          <OptionalField label="使用地点" name="location" checked={hasLocation}
            onCheckedChange={v => { setHasLocation(v); if (!v) editForm.setFieldValue('location', null) }}>
            <Input placeholder="如 设备仓、车间A" />
          </OptionalField>
          <OptionalField label="归属项目" name="project" checked={hasProject}
            onCheckedChange={v => { setHasProject(v); if (!v) editForm.setFieldValue('project', null) }}>
            <Input placeholder="如 XX产线技改项目" />
          </OptionalField>
          <OptionalField label="详细规格参数" name="spec_params" checked={hasSpecParams}
            onCheckedChange={v => { setHasSpecParams(v); if (!v) editForm.setFieldValue('spec_params', null) }}>
            <Input.TextArea rows={3} placeholder="如 电压/功率/尺寸等详细参数" />
          </OptionalField>
          <OptionalField label="备注" name="remark" checked={hasRemark}
            onCheckedChange={v => { setHasRemark(v); if (!v) editForm.setFieldValue('remark', null) }}>
            <Input.TextArea rows={2} placeholder="其他补充说明" />
          </OptionalField>
          <Form.Item name="min_stock" label="最低库存预警">
            <InputNumber min={0} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item name="max_stock" label="最高库存预警（超储上限，留空表示不设上限）">
            <InputNumber min={0} style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Drawer>

      <Drawer
        title={ordersRecord ? `${ordersRecord.name}（${ordersRecord.sku}）相关出入库单` : ''}
        open={!!ordersRecord} onClose={() => setOrdersRecord(null)} width={800}
      >
        {ordersRecord && <ProductOrdersPanel productId={ordersRecord.id} />}
      </Drawer>

      <Drawer
        title={detailRecord ? `${detailRecord.name}（${detailRecord.sku}）详情` : ''}
        open={!!detailRecord} onClose={() => setDetailRecord(null)} width={560}
        footer={detailRecord && (
          <div style={{ textAlign: 'right' }}>
            <Button type="primary" onClick={() => { const r = detailRecord; setDetailRecord(null); openEdit(r) }}>编辑</Button>
          </div>
        )}
      >
        {detailRecord && (
          <Descriptions column={1} bordered size="small" labelStyle={{ width: 110, whiteSpace: 'nowrap' }}>
            <Descriptions.Item label="物料名称">{detailRecord.name}</Descriptions.Item>
            <Descriptions.Item label="型号">{detailRecord.sku}</Descriptions.Item>
            <Descriptions.Item label="条形码">{detailRecord.barcode || '—'}</Descriptions.Item>
            <Descriptions.Item label="物料类型">{detailRecord.category || '—'}</Descriptions.Item>
            <Descriptions.Item label="二级分类">{detailRecord.subcategory || '—'}</Descriptions.Item>
            <Descriptions.Item label="品牌">{detailRecord.brand || '—'}</Descriptions.Item>
            <Descriptions.Item label="供应商">{detailRecord.supplier || '—'}</Descriptions.Item>
            <Descriptions.Item label="单价">{detailRecord.unit_price != null ? `¥${detailRecord.unit_price}` : '—'}</Descriptions.Item>
            <Descriptions.Item label="单位">{detailRecord.unit}</Descriptions.Item>
            <Descriptions.Item label="购买时间">{detailRecord.purchase_date || '—'}</Descriptions.Item>
            <Descriptions.Item label="使用地点">{detailRecord.location || '—'}</Descriptions.Item>
            <Descriptions.Item label="拥有方式">{detailRecord.ownership || '—'}</Descriptions.Item>
            <Descriptions.Item label="归属项目">{detailRecord.project || '—'}</Descriptions.Item>
            <Descriptions.Item label="详细规格参数">
              <div style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-all' }}>{detailRecord.spec_params || '—'}</div>
            </Descriptions.Item>
            <Descriptions.Item label="备注">
              <div style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-all' }}>{detailRecord.remark || '—'}</div>
            </Descriptions.Item>
            <Descriptions.Item label="最低库存预警">{detailRecord.min_stock}</Descriptions.Item>
            <Descriptions.Item label="最高库存预警">{detailRecord.max_stock ?? '不设上限'}</Descriptions.Item>
            <Descriptions.Item label="资产编号追踪">
              <Tag color={detailRecord.enable_serial ? 'green' : 'default'}>{detailRecord.enable_serial ? '已启用' : '未启用'}</Tag>
            </Descriptions.Item>
          </Descriptions>
        )}
      </Drawer>

      <style>{`
        .col-resize-handle:hover > span { background: #1677ff !important; width: 2px !important; }
      `}</style>
    </div>
  )
}
